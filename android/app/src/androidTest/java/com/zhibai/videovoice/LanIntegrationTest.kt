package com.zhibai.videovoice

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.network.LanClient
import com.zhibai.videovoice.network.Pairing
import com.zhibai.videovoice.storage.Format
import com.zhibai.videovoice.storage.Reference
import com.zhibai.videovoice.storage.StudioStore
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.abs

@RunWith(AndroidJUnit4::class)
class LanIntegrationTest {
    @Test fun rejectExternalAndMalformedAddresses() {
        val pin = "f".repeat(64)
        for (bad in listOf("example.org", "8.8.8.8", "10.0.0.256", "127.0.0.1", "10.0.0.1:1")) {
            assertTrue(runCatching { Pairing.scan("VV1|$bad|$pin|123456") }.isFailure)
        }
        assertTrue(runCatching { Pairing.scan("VV1|192.168.1.2||000000") }.isFailure)
        assertEquals("192.168.0.7", Pairing.scan("VV1|192.168.0.7|$pin|654321").host)
    }

    // Opt in on an isolated device with a disposable PC session. No phone model
    // or microphone permission is needed. Only synthesized audio is sent back.
    @Test fun receiveAndReopenAfterDisconnect() {
        val arg = InstrumentationRegistry.getArguments().getString("vvLan")
        assumeTrue(arg != null)
        val info = Pairing.scan(requireNotNull(arg))
        val differentPin = (if (info.pin.startsWith("0")) "1" else "0") + info.pin.drop(1)
        val mismatch = runCatching { LanClient(info.host, differentPin).pair(info.code) }
        assertTrue(mismatch.exceptionOrNull()?.message?.contains("校验失败") == true)
        val client = LanClient(info.host, info.pin)
        val catalog = client.pair(info.code)
        assertTrue(catalog.models.containsAll(listOf(Model.QWEN17, Model.CLONE17)))
        assertEquals(catalog.models, client.refresh().models)
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val store = StudioStore(ctx)
        val preset = client.speech(Model.QWEN17, { error("No local models") }) {}
        val audio = preset.synthesize("你好，世界。",110,1f)
        assertTrue(audio.any { abs(it) > .003f })
        val clip = FloatArray(3 * RATE) { audio[it % audio.size] }
        val features = client.extract(Model.CLONE17,clip,false) {}
        assertEquals(8192, features.size)
        val profile = Profile(1234,"合成测试",false,Model.CLONE17)
        val remote = client.speech(Model.CLONE17,{ Reference(profile,"",features) }) {}
        val text = "欢迎使用。你好。"
        val script = Script(text, splitText(text).map { Line(it) }, Settings(model = Model.CLONE17,personal17 = 1234))
        val steps = mutableListOf<Int>()
        val take = store.generate(script, remote, false, {}) { index, _ -> steps.add(index) }
        client.leave()
        assertTrue(runCatching { client.refresh() }.isFailure)
        assertEquals(listOf(0,1),steps)
        val restored = StudioStore(ctx).load().second.first { it.dir == take.dir }
        assertTrue(restored.file(Format.WAV).length() > 4800)
        assertTrue(restored.file(Format.SRT).readText().contains("欢迎使用。"))
        assertTrue(store.prepareFile(restored, Format.MP3) {}.length() > 1024)
        assertTrue(restored.info.peaks.any { it > 0 })
        store.remove(restored)
    }
}
