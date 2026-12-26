package com.zhibai.videovoice

import com.zhibai.videovoice.domain.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CancellationException

class NarrationTest {
    @get:Rule val dir = TemporaryFolder()

    @Test fun splitsLikeDesktop() {
        assertEquals(listOf("价格 3.14 元。", "“来吗？”", "OK.", "Next!", "好……"),
            splitText("价格　 3.14 元。“来吗？”\r\nOK. Next! 好……\n—"))
        val long = "测试".repeat(9) + "，" + "长".repeat(60)
        val parts = splitText(long)
        assertEquals(listOf(19, 36, 24), parts.map { it.length })
        assertEquals(long, parts.joinToString(""))
        assertTrue(splitText("。🎙️").isEmpty())
        val emoji = "中".repeat(35) + "🎧" + "a".repeat(20)
        assertTrue(splitText(emoji).none { it.last().isHighSurrogate() })
    }

    @Test fun preservesSpeakerButDropsAnOutdatedReading() {
        val old = listOf(Line("早。", 58, "早上好"), Line("行。", 3, "型"))
        val edit = revise(old, "你好。行。")
        assertEquals(Line("你好。", 58), edit.first())
        assertEquals(old.last(), edit.last())
        assertEquals(old, revise(old, "新。早。行。").drop(1))
        assertEquals(old.take(1), revise(old, "早。"))
        assertEquals(listOf(Line("行。", 3, "型")), revise(old, "行。"))
    }

    @Test fun readsTextAndSubtitles() {
        val srt = "1\r\n00:00:01,123 --> 00:00:03,000\r\n<i>你好</i>\r\nworld\r\n\r\n2\r\n00:00:05.000 --> 00:00:07.001\r\n{\\an8}再见"
        assertEquals("你好 world\n再见", readScript(srt.toByteArray(Charsets.UTF_16), true))
        assertEquals("中文", readScript("中文".toByteArray(charset("GB18030")), false))
        assertEquals("文字", readScript("\uFEFF文字".toByteArray(), false))
        assertThrows(IllegalArgumentException::class.java) { readScript("bad".toByteArray(), true) }
    }

    @Test fun exactDesktopSpeakerIds() {
        assertEquals("女声 01", speakerName(3))
        assertEquals("女声 55", speakerName(57))
        assertEquals("男声 01", speakerName(58))
        assertEquals("男声 45", speakerName(102))
        assertEquals(100, SPEAKERS.count())
    }

    @Test fun producesPcmAndMatchingCaptions() {
        val lines = listOf(Line("银行。", 61, "银航。"), Line("早。"))
        val calls = mutableListOf<Triple<String, Int, Float>>()
        val engine = Speech { text, sid, speed ->
            calls += Triple(text, sid, speed)
            FloatArray(RATE / 2) { .75f }
        }
        val output = render(dir.root, lines, Settings(4, 120, 160, 250), engine)
        assertEquals(listOf(Triple("银航。", 61, 1.2f), Triple("早。", 4, 1.2f)), calls)
        assertEquals(1250, output.durationMs)
        val audio = ByteBuffer.wrap(dir.root.resolve("voice.wav").readBytes()).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(44 + 60000, audio.capacity())
        assertEquals(24000, audio.getInt(24))
        assertEquals(60000, audio.getInt(40))
        assertEquals(32767, audio.getShort(44 + 300).toInt())
        assertEquals(0, audio.getShort(44 + 24500).toInt())
        val srt = dir.root.resolve("voice.srt").readText()
        assertEquals("\uFEFF1\n00:00:00,000 --> 00:00:00,500\n银行。\n\n2\n00:00:00,750 --> 00:00:01,250\n早。\n\n", srt)
        assertTrue(output.peaks.max() > 0)
    }

    @Test fun rejectsInvalidAudioAndStopsBetweenLines() {
        val lines = listOf(Line("一。"), Line("二。"))
        for (bad in listOf(floatArrayOf(), FloatArray(500), floatArrayOf(.2f, Float.NaN))) {
            assertThrows(IllegalArgumentException::class.java) {
                render(dir.root, lines, Settings(), Speech { _, _, _ -> bad })
            }
        }
        var calls = 0
        assertThrows(CancellationException::class.java) {
            render(dir.root, lines, Settings(), Speech { _, _, _ -> calls++; FloatArray(500) { .1f } },
                checkActive = { if (calls == 1) throw CancellationException() })
        }
        assertEquals(1, calls)
    }
}
