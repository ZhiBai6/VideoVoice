package com.zhibai.videovoice

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.audio.QwenNative
import com.zhibai.videovoice.models.ModelLibrary
import com.zhibai.videovoice.domain.*
import java.io.File
import kotlin.math.abs
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class QwenNativeTest {
    @Test fun nativeRuntimeLoadsWithoutModelFiles() {
        // Exercise JNI linkage even on a clean, offline installation.
        QwenNative.cancel()
        assertEquals(0L, QwenNative.open(byteArrayOf(), byteArrayOf()))
    }

    @Test fun customAndBaseUseOnlyASyntheticReference() = synthesizeAndClone(Model.QWEN, Model.CLONE)

    @Test fun customAndBase17UseOnlyASyntheticReference() = synthesizeAndClone(Model.QWEN17, Model.CLONE17)

    private fun synthesizeAndClone(custom: Model, clone: Model) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val library = ModelLibrary(File(context.noBackupFilesDir, "models"))
        val installed = library.inventory().installed
        assumeTrue(clone in installed && custom in installed)
        fun load(model: Model): Long {
            val files = library.filesFor(installed.getValue(model))
            return QwenNative.open(files.model.absolutePath.toByteArray(),
                checkNotNull(files.codec).absolutePath.toByteArray()).also { assertNotEquals(0L, it) }
        }
        val text = "清晨，第一缕阳光落在窗台，窗外的树叶随风轻轻摇动。".toByteArray()
        val preset = load(custom)
        val sample = try {
            checkNotNull(QwenNative.speak(preset, text, 0, 220, null, null, custom.voiceDim))
        } finally { QwenNative.release(preset) }
        assertTrue("Reference length ${sample.size}", sample.size in 3 * RATE..30 * RATE)
        val base = load(clone)
        try {
            for (transcribed in listOf(false, true)) {
                val features = checkNotNull(QwenNative.extract(base, sample, transcribed, clone.voiceDim))
                val extra = features.size - clone.voiceDim * Float.SIZE_BYTES
                assertTrue(if (transcribed) extra in 64..375 * 64 && extra % 64 == 0 else extra == 0)
                val output = checkNotNull(QwenNative.speak(base, "你好，欢迎使用离线配音。".toByteArray(), 0, 130,
                    features, if (transcribed) text else null, clone.voiceDim))
                assertTrue(output.size in RATE / 2..13 * RATE && output.all { it.isFinite() } &&
                    output.any { abs(it) > .01f })
            }
        } finally { QwenNative.release(base) }
    }
}
