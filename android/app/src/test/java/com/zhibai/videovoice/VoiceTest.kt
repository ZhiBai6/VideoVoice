package com.zhibai.videovoice

import com.zhibai.videovoice.audio.Resampler
import com.zhibai.videovoice.audio.adjustTempo
import com.zhibai.videovoice.audio.reference
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.Profiles
import java.io.DataOutputStream
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import kotlin.math.*

class VoiceTest {
    @get:Rule val temp = TemporaryFolder()

    private fun tone(rate: Int, length: Int, hz: Int) =
        FloatArray(length * rate) { i -> .4f * sin(2 * PI * hz * i / rate).toFloat() }

    @Test fun referenceChecksDurationLevelAndOutputRate() {
        for (rate in listOf(16000, 24000, 44100, 48000)) {
            val audio = reference(tone(rate, 3, 440), rate)
            assertEquals(3 * RATE, audio.size)
            assertTrue(audio.max() in .88f..1f)
        }
        assertThrows(IllegalArgumentException::class.java) { reference(FloatArray(RATE * 4), RATE) }
        assertThrows(IllegalArgumentException::class.java) { reference(tone(RATE, 2, 440), RATE) }
        assertThrows(IllegalArgumentException::class.java) { reference(tone(RATE, 31, 440), RATE) }
        assertThrows(IllegalArgumentException::class.java) {
            reference(tone(RATE, 3, 440).apply { this[1] = Float.NaN }, RATE)
        }
        val aboveNyquist = Resampler(48000).convert(tone(48000, 1, 19000))
        assertTrue(aboveNyquist.sliceArray(100..2000).max() < .005f)
    }

    @Test fun changingSpeedKeepsSpeechPitchAndTotalDuration() {
        val input = tone(RATE, 1, 300)
        for (speed in listOf(.65f, 1f, 1.55f)) {
            val audio = adjustTempo(input, speed)
            assertEquals((RATE / speed).roundToInt(), audio.size)
            val crossings = (1 until audio.size).count { audio[it - 1] < 0 && audio[it] >= 0 }
            assertEquals(300.0, crossings * RATE.toDouble() / audio.size, 5.0)
        }
    }

    @Test fun privateVoiceFeaturesCanBeRestoredAndErasedWithoutAnAudioFile() {
        val dir = temp.newFolder()
        val store = Profiles(dir)
        val embedding = ByteArray(4096) { 1 }
        val a = store.save("旁白", "", embedding)
        val b = store.save("清晨", "这是录音原文", embedding + ByteArray(64))
        assertTrue(a.id != b.id && a.id >= 1000 && b.id >= 1000)
        assertEquals(setOf(a, b), Profiles(dir).list().toSet())
        assertEquals("这是录音原文", store.load(b.id).text)
        assertArrayEquals(embedding, store.load(a.id).features)
        assertTrue(dir.listFiles()!!.all { it.extension == "voice" })
        assertThrows(IllegalArgumentException::class.java) { store.save("旁白", "", embedding) }
        assertThrows(IllegalArgumentException::class.java) { store.save("损坏", "文字", embedding) }
        assertThrows(IllegalArgumentException::class.java) { store.save("缺失", "", ByteArray(4095)) }
        store.remove(a)
        assertThrows(IllegalArgumentException::class.java) { store.load(a.id) }
        assertEquals(listOf(b), store.list())
    }

    @Test fun identifiesLegacyAndLargeProfilesEvenWhenTheirPayloadsAreTheSameLength() {
        val dir = temp.newFolder()
        val store = Profiles(dir)
        val data = ByteArray(8192 + 64 * 40)
        DataOutputStream(dir.resolve("1001.voice").outputStream()).use {
            it.writeInt(1)
            it.writeUTF("旁白")
            it.writeUTF("你好")
            it.writeInt(data.size)
            it.write(data)
        }
        val large = store.save("旁白", "你好", data, Model.CLONE17)
        assertEquals(Model.CLONE, store.load(1001).profile.model)
        assertEquals(Model.CLONE17, store.load(large.id).profile.model)
        assertEquals(2, Profiles(dir).list().size)
        val plain = store.save("新音色", "", ByteArray(8192), Model.CLONE17)
        assertEquals(plain, store.load(plain.id).profile)
        assertThrows(IllegalArgumentException::class.java) { store.save("损坏", "", ByteArray(4096), Model.CLONE17) }
        assertThrows(IllegalArgumentException::class.java) { store.save("错误", "", ByteArray(8192), Model.CLONE) }
        store.remove(large)
        assertEquals("旁白", store.load(1001).profile.name)
    }

    @Test fun changingEnginesDoesNotEraseVoiceSelections() {
        val line = Line("早上好。", 58).withVoice(Model.QWEN, 115).withVoice(Model.CLONE, 1981)
            .withVoice(Model.CLONE17, 2134)
        val revised = revise(listOf(line), "中午好。").single()
        assertEquals(line.copy(text = "中午好。"), revised)
        val expected = mapOf(Model.SMALL to 58, Model.MELO to 103, Model.QWEN to 115,
            Model.CLONE to 1981, Model.FULL to 58, Model.QWEN17 to 115, Model.CLONE17 to 2134)
        val settings = Settings(model = Model.CLONE).choose(1234).copy(model = Model.CLONE17)
        assertNull(settings.selected)
        assertEquals(1234, settings.choose(5678).copy(model = Model.CLONE).selected)
        val onlyLarge = Line("你好。").withVoice(Model.CLONE17, 5678)
        assertEquals(5678, revise(listOf(onlyLarge), "早上好。").single().assigned(Model.CLONE17))
        val speakerIds = mutableListOf<Int>()
        val engine = Speech { _, speaker, _ -> speakerIds += speaker; FloatArray(9000) { .15f } }
        for (model in expected.keys) render(temp.newFolder(), listOf(revised), Settings(model = model), engine)
        assertEquals(expected.values.toList(), speakerIds)
        assertEquals("京腔", speakerName(115))
        assertEquals("Aiden", speakerName(118))
        assertEquals(9, QWEN_SPEAKERS.count())
        assertEquals("音色已移除", label(1981, emptyList()))
    }
}
