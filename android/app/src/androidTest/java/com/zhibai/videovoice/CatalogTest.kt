package com.zhibai.videovoice

import androidx.test.ext.junit.runners.AndroidJUnit4
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.models.parseApi
import com.zhibai.videovoice.models.parseHuggingFace
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith

/** Runs the actual platform JSON parser without contacting a server. */
@RunWith(AndroidJUnit4::class)
class CatalogTest {
    @Test fun qwenReleaseRequiresMatchingSharedTokenizer() {
        val models = initialCatalog.values.filter { it.model.isQwen }
        val siblings = JSONArray()
        models.flatMap { it.files }.distinct().forEach { file ->
            siblings.put(JSONObject().put("rfilename", file.name).put("size", file.bytes)
                .put("lfs", JSONObject().put("size", file.bytes).put("sha256", file.digest)))
        }
        val meta = JSONObject().put("id", "Serveurperso/Qwen3-TTS-GGUF")
            .put("sha", models.first().revision).put("lastModified", models.first().published.toString())
            .put("siblings", siblings)
        assertEquals(models, parseHuggingFace(meta.toString()))
        siblings.getJSONObject(0).getJSONObject("lfs").put("size", 1)
        assertThrows(IllegalArgumentException::class.java) { parseHuggingFace(meta.toString()) }
        siblings.remove(0)
        assertThrows(NoSuchElementException::class.java) { parseHuggingFace(meta.toString()) }
    }

    @Test fun githubUsesOnlyUploadedSupportedAssetsWithDigests() {
        val models = initialCatalog.values.filterNot { it.model.isQwen }
        val assets = JSONArray()
        models.forEach { release ->
            assets.put(JSONObject().put("name", release.archive).put("size", release.bytes)
                .put("state", "uploaded").put("digest", "sha256:" + release.digest)
                .put("updated_at", release.published.toString()))
        }
        val feed = JSONObject().put("tag_name", "tts-models").put("assets", assets)
        assertEquals(models, parseApi(feed.toString()))
        assets.getJSONObject(0).remove("digest")
        assets.getJSONObject(1).put("state", "new")
        assets.getJSONObject(2).put("name", "unsupported.tar.bz2")
        assertEquals(emptyList<Release>(), parseApi(feed.toString()))
    }
}
