package com.zhibai.videovoice

import android.media.MediaMetadataRetriever
import androidx.core.content.FileProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.audio.OfflineVoice
import com.zhibai.videovoice.models.ModelLibrary
import com.zhibai.videovoice.audio.encodeMp3
import com.zhibai.videovoice.audio.readReference
import com.zhibai.videovoice.domain.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files
import kotlin.math.PI
import kotlin.math.sin

@RunWith(AndroidJUnit4::class)
class OfflineTest {
    @Test fun importsWavAndMp3ThroughTheDeviceDecoderWithoutMicrophoneAccess() {
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        val takes = File(app.filesDir, "takes").apply { mkdirs() }
        val dir = Files.createTempDirectory(takes.toPath(), ".decoder-test-").toFile()
        try {
            val seconds = 4
            val source = FloatArray(seconds * RATE) { .22f * sin(it * 2 * PI * 370 / RATE).toFloat() }
            render(dir, listOf(Line("音频解码测试")), Settings(), Speech { _, _, _ -> source })
            val wav = File(dir, "voice.wav")
            val mp3 = File(dir, "voice.mp3")
            encodeMp3(wav, mp3)
            for (file in listOf(wav, mp3)) {
                val uri = FileProvider.getUriForFile(app, "${app.packageName}.share", file)
                val decoded = readReference(app, uri) {}
                assertEquals(seconds.toDouble(), decoded.size.toDouble() / RATE, .15)
                assertTrue(decoded.max() > .5f && decoded.min() < -.5f)
            }
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun installedApkSynthesizesBothVoicesOffline() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val library = ModelLibrary(File(context.noBackupFilesDir, "models"))
        val installed = library.inventory().installed
        org.junit.Assume.assumeTrue(Model.SMALL in installed)
        val dir = File(context.cacheDir, "offline-test").apply { mkdirs() }
        val lines = listOf(Line("欢迎使用离线配音。", 3), Line("今天是十二月。Hello!", 102))
        val output = OfflineVoice().use { engine ->
            engine.prepare(Model.SMALL, library.filesFor(installed.getValue(Model.SMALL)))
            render(dir, lines, Settings(), engine)
        }
        assertTrue(output.durationMs in 1000..20000)
        assertTrue(output.peaks.max() > 3)
        val wav = File(dir, "voice.wav")
        val mp3 = File(dir, "voice.mp3")
        encodeMp3(wav, mp3)
        for (file in listOf(wav, mp3)) {
            val reader = MediaMetadataRetriever()
            try {
                reader.setDataSource(file.absolutePath)
                val duration = reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toInt()
                assertEquals(output.durationMs.toDouble(), duration.toDouble(), 150.0)
            } finally {
                reader.release()
            }
        }
        assertTrue(File(dir, "voice.srt").readText().contains("Hello!"))
    }
}
