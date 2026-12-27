package com.zhibai.videovoice

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.audio.OfflineVoice
import com.zhibai.videovoice.domain.Model
import com.zhibai.videovoice.domain.initialCatalog
import com.zhibai.videovoice.models.ModelLibrary
import com.zhibai.videovoice.network.DownloadRoute
import com.zhibai.videovoice.network.Progress
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Opt-in only. Use a disposable debug device. Never contact a mirror during normal test runs. */
@RunWith(AndroidJUnit4::class)
class MirrorTest {
    @Test fun installRequestedModelsFromPrimaryMirror() {
        val keys = InstrumentationRegistry.getArguments().getString("mirrorModels").orEmpty()
        assumeTrue(keys.isNotEmpty())
        val requested = keys.split(',').map { requireNotNull(Model.byKey(it)) }
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val library = ModelLibrary(File(context.noBackupFilesDir, "models"))
        library.open()
        for (model in requested) {
            val target = initialCatalog.getValue(model)
            val installed = library.inventory().installed[model]
            // Never replace existing test data.
            if (installed != null) {
                assertEquals(target.identity, installed.identity)
                continue
            }
            var last = ""
            val progress: Progress = { stage, done, total ->
                val status = "${model.key} $stage " + if (total > 0) "${done * 10 / total}/10" else ""
                if (status != last) Log.i("VideoVoiceMirror", status)
                last = status
            }
            OfflineVoice().use { engine ->
                library.download(target, DownloadRoute.PRIMARY, progress, engine::probe)
            }
            assertEquals(target, library.inventory().installed[model])
        }
    }
}
