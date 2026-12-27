package com.zhibai.videovoice.models

import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.network.*
import org.json.JSONObject
import java.time.Instant
import java.util.concurrent.CancellationException

private const val REPO = "k2-fsa/sherpa-onnx"
private const val API = "https://api.github.com/repos/$REPO/releases/tags/tts-models"
private const val PAGE = "https://github.com/$REPO/releases/expanded_assets/tts-models"
private const val SOURCE = "https://github.com/$REPO/releases/download/tts-models/"
private const val HF_REPO = "Serveurperso/Qwen3-TTS-GGUF"
private const val HF_API = "https://huggingface.co/api/models/$HF_REPO?blobs=true"
private const val HF_SOURCE = "https://huggingface.co/$HF_REPO/resolve/"

internal fun modelUrl(release: Release, data: ModelFile): String {
    require(data in release.files)
    return if (release.model.isQwen) "$HF_SOURCE${release.revision}/${data.name}?download=true"
    else SOURCE + data.name
}

// A mirror can confirm a known file, but cannot introduce a new digest or change its publication date.
internal fun pinnedMirrorRelease(release: Release): Release? = initialCatalog[release.model]?.takeIf {
    it.files == release.files && it.revision == release.revision
}

data class ModelCheck(val found: Map<Model, Release>, val usedMirror: Boolean)

class ModelSource {
    /** Query the publisher for new digests. When unavailable, check known packages on the mirror. */
    fun check(progress: Progress): ModelCheck {
        val known = mutableMapOf<Model, Release>()
        var usedMirror = false
        fun attempt(read: () -> List<Release>) {
            try {
                read().forEach { release ->
                    val old = known[release.model]
                    if (old == null || release.newerThan(old)) known[release.model] = release
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Try the remaining endpoints. A partial response is reported as such.
            }
        }
        fun load(url: String) = metadata(url, "正在检查模型更新", progress)
        fun mirror(url: String, parse: (String) -> List<Release>) = attempt {
            val data = metadata(downloadUrls(url, DownloadRoute.PRIMARY).single(), "正在核对镜像目录", progress)
            parse(data).mapNotNull(::pinnedMirrorRelease).filterNot { it.model in known }
                .also { if (it.isNotEmpty()) usedMirror = true }
        }
        fun missing(qwen: Boolean) = Model.entries.any { it.isQwen == qwen && it !in known }
        attempt { parseApi(load(API)) }
        if (missing(false)) attempt {
            parsePage(load(PAGE)) { name ->
                progress("正在核对新版大小", 0, 0)
                request(SOURCE + name, head = true) { it.contentLengthLong }
            }
        }
        if (missing(false)) mirror(API, ::parseApi)
        attempt { parseHuggingFace(load(HF_API)) }
        if (missing(true)) mirror(HF_API, ::parseHuggingFace)
        check(known.isNotEmpty()) { "无法获取有效版本信息。已安装的模型可继续离线使用。" }
        return ModelCheck(known, usedMirror)
    }
}

internal fun parseHuggingFace(json: String): List<Release> {
    val root = JSONObject(json)
    require(root.getString("id") == HF_REPO)
    val revision = root.getString("sha")
    val published = Instant.parse(root.getString("lastModified"))
    val siblings = root.getJSONArray("siblings")
    val files = buildMap {
        for (i in 0 until siblings.length()) {
            val file = siblings.getJSONObject(i)
            val name = file.optString("rfilename")
            if (name !in setOf(TOKENIZER, Model.QWEN.filename, Model.CLONE.filename)) continue
            val lfs = file.getJSONObject("lfs")
            require(file.getLong("size") == lfs.getLong("size"))
            put(name, ModelFile(name, file.getLong("size"), lfs.getString("sha256")))
        }
    }
    return listOfNotNull(files[Model.QWEN.filename], files[Model.CLONE.filename]).map {
        Release(it.name, it.bytes, it.digest, published, revision, files.getValue(TOKENIZER))
    }
}

internal fun parseApi(json: String): List<Release> {
    val root = JSONObject(json)
    require(root.getString("tag_name") == "tts-models")
    val assets = root.getJSONArray("assets")
    return buildList {
        for (index in 0 until assets.length()) {
            val row = assets.optJSONObject(index) ?: continue
            val name = row.optString("name")
            if (Model.forArchive(name) == null || row.optString("state") != "uploaded") continue
            val hash = row.optString("digest")
            if (!hash.startsWith("sha256:")) continue
            runCatching {
                Release(name, row.getLong("size"), hash.removePrefix("sha256:"), Instant.parse(row.getString("updated_at")))
            }.getOrNull()?.let { add(it) }
        }
    }
}

internal fun parsePage(html: String, length: (String) -> Long): List<Release> {
    val file = Regex("""href="/$REPO/releases/download/tts-models/([a-zA-Z0-9_.-]+\.tar\.bz2)"""")
    val digest = Regex("""sha256:([a-f0-9]{64})\b""")
    val timestamp = Regex("""datetime="([^"]+)"""")
    return html.splitToSequence("</li>").mapNotNull { item ->
        val link = file.find(item) ?: return@mapNotNull null
        val name = link.groupValues[1]
        val model = Model.forArchive(name) ?: return@mapNotNull null
        val sha = digest.find(item, link.range.last)?.groupValues?.get(1) ?: return@mapNotNull null
        val date = timestamp.find(item, link.range.last)?.groupValues?.get(1) ?: return@mapNotNull null
        try {
            val known = initialCatalog.getValue(model)
            val bytes = if (known.digest == sha && known.archive == name) known.bytes else length(name)
            Release(name, bytes, sha, Instant.parse(date))
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            null
        }
    }.toList()
}
