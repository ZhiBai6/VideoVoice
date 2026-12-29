package com.zhibai.videovoice

import android.os.Debug
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.audio.QwenNative
import com.zhibai.videovoice.domain.Model
import com.zhibai.videovoice.domain.RATE
import com.zhibai.videovoice.models.ModelLibrary
import java.io.File
import kotlin.math.abs
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Opt in with -e qwenBench 1 on a disposable device with both 1.7B models installed. */
@RunWith(AndroidJUnit4::class)
class QwenPerformanceTest {
    private val prompt = "你好，世界。".toByteArray()

    private fun report(stage: String, start: Long, samples: FloatArray? = null) {
        val ms = SystemClock.elapsedRealtime() - start
        val memory = File("/proc/self/status").readLines().filter {
            it.startsWith("VmHWM:") || it.startsWith("VmRSS:") || it.startsWith("RssAnon:") || it.startsWith("VmSwap:")
        }.joinToString(" ") { it.replace(Regex("\\s+"), " ") }
        val frames = samples?.size ?: 0
        val rtf = if (frames > 0) ms * RATE / (1000.0 * frames) else 0.0
        Log.i("VVBench", "$stage ms=$ms samples=$frames rtf=$rtf " +
            "heapKiB=${Debug.getNativeHeapAllocatedSize() / 1024} $memory checksum=${samples?.contentHashCode()}")
    }

    @Test fun measureOfflineSynthesis() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("qwenBench") == "1")
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        val library = ModelLibrary(File(app.noBackupFilesDir, "models"))
        val installed = library.inventory().installed
        fun <T> withModel(model: Model, block: (Long) -> T): T {
            val files = library.filesFor(installed.getValue(model))
            val start = SystemClock.elapsedRealtime()
            val handle = QwenNative.open(files.model.path.toByteArray(), checkNotNull(files.codec).path.toByteArray())
            check(handle != 0L)
            return try {
                report("open-${model.key}", start)
                block(handle)
            } finally {
                QwenNative.release(handle)
                report("closed-${model.key}", start)
            }
        }
        fun speak(handle: Long, name: String, ref: ByteArray? = null): FloatArray {
            val start = SystemClock.elapsedRealtime()
            val audio = checkNotNull(QwenNative.speak(handle, prompt, 0, 110, ref, null,
                if (ref == null) 0 else Model.CLONE17.voiceDim, seed = 42))
            report(name, start, audio)
            assertTrue(audio.size >= RATE / 2 && audio.all { it.isFinite() } && audio.any { abs(it) > .003f })
            return audio
        }
        val sample = withModel(Model.QWEN17) { handle ->
            val first = speak(handle, "preset-first")
            val warm = speak(handle, "preset-warm")
            assertArrayEquals(first, warm, 0f)
            warm
        }
        // Identical, synthetic, three-second reference. Never read the user's recordings or profiles.
        val reference = FloatArray(RATE * 3) { sample[it % sample.size] }
        withModel(Model.CLONE17) { handle ->
            val start = SystemClock.elapsedRealtime()
            val voice = checkNotNull(QwenNative.extract(handle, reference, false, Model.CLONE17.voiceDim))
            report("extract", start)
            assertEquals(Model.CLONE17.voiceDim * Float.SIZE_BYTES, voice.size)
            speak(handle, "clone-first", voice)
        }
    }
}
