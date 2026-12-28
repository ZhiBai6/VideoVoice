package com.zhibai.videovoice

import android.content.ContextWrapper
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CancellationException

@RunWith(AndroidJUnit4::class)
class StoreTest {
    @Test fun keepsEditsAndOnlyPublishesCompleteRenders() {
        val target = InstrumentationRegistry.getInstrumentation().targetContext
        val temp = Files.createTempDirectory(target.cacheDir.toPath(), "studio-test").toFile()
        val isolated = object : ContextWrapper(target) {
            override fun getFilesDir() = temp
            override fun getCacheDir() = File(temp, "cache")
        }
        try {
            val script = Script("你好。银行。", listOf(Line("你好。"), Line("银行。", 58, "银航。")),
                Settings(speed = 85, gap = 500))
            val store = StudioStore(isolated)
            val engine = Speech { _, _, _ -> FloatArray(12000) { .1f } }
            store.save(script)
            try {
                store.generate(script, engine, false, { throw CancellationException() }) { _, _ -> }
                fail("Cancellation must propagate")
            } catch (_: CancellationException) { }
            assertTrue(File(temp, "takes").listFiles()!!.isEmpty())
            store.generate(script, engine, true, {}) { _, _ -> }
            assertTrue(store.load().second.isEmpty())
            val take = store.generate(script, engine, false, {}) { _, _ -> }
            assertEquals(script to listOf(take), StudioStore(isolated).load())
            assertTrue(take.file(Format.SRT).readText().contains("银行。"))
            assertFalse(take.file(Format.SRT).readText().contains("银航。"))
            val mp3 = store.prepareFile(take, Format.MP3) {}
            assertTrue(mp3.length() > 0)
            store.remove(take)
            assertFalse(mp3.exists())
            assertEquals(script, store.load().first)
            assertTrue(store.load().second.isEmpty())
            val clone = script.copy(
                settings = script.settings.copy(model = Model.CLONE17, personal = 1111, personal17 = 2222),
                lines = listOf(Line("你好。", personal17 = 3333), Line("银行。", personal = 4444, personal17 = 5555))
            )
            store.save(clone)
            assertEquals(clone, StudioStore(isolated).load().first)
        } finally {
            temp.deleteRecursively()
        }
    }
}
