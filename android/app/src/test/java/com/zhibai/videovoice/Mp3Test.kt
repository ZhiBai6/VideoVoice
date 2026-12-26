package com.zhibai.videovoice

import com.zhibai.videovoice.audio.encodeMp3
import com.zhibai.videovoice.domain.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import kotlin.math.sin

class Mp3Test {
    @get:Rule val dir = TemporaryFolder()

    @Test fun encodesWholeLastPartialBlock() {
        render(dir.root, listOf(Line("音频")), Settings(), Speech { _, _, _ ->
            FloatArray(RATE) { .1f * sin(it * 0.14f) }
        })
        val mp3 = dir.root.resolve("voice.mp3")
        encodeMp3(dir.root.resolve("voice.wav"), mp3)
        val bytes = mp3.readBytes()
        assertTrue(bytes.size in 16000..18000)
        assertEquals(0xff, bytes[0].toInt() and 255)
        assertEquals(0xe0, bytes[1].toInt() and 0xe0)
    }
}
