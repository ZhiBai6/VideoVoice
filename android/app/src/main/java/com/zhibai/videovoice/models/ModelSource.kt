package com.zhibai.videovoice.models

import com.zhibai.videovoice.domain.*
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.URL
import java.time.Instant
import java.util.concurrent.CancellationException
import javax.net.ssl.HttpsURLConnection

typealias Progress = (String, Long, Long) -> Unit

private const val REPO = "k2-fsa/sherpa-onnx"
private const val API = "https://api.github.com/repos/$REPO/releases/tags/tts-models"
private const val PAGE = "https://github.com/$REPO/releases/expanded_assets/tts-models"
private const val SOURCE = "https://github.com/$REPO/releases/download/tts-models/"
private const val HF_REPO = "Serveurperso/Qwen3-TTS-GGUF"
private const val HF_API = "https://huggingface.co/api/models/$HF_REPO?blobs=true"
private const val HF_SOURCE = "https://huggingface.co/$HF_REPO/resolve/"
private val downloadHosts = setOf("github.com", "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com", "objects.githubusercontent.com")

internal fun validDownload(url: URL, huggingFace: Boolean = false): Boolean {
    val allowed = if (huggingFace) {
        url.host == "huggingface.co" || url.host.endsWith(".cdn.hf.co") ||
            url.host == "cas-bridge.xethub.hf.co" || url.host == "cdn-lfs.huggingface.co"
    } else url.host in downloadHosts
    return allowed && url.protocol == "https" && url.userInfo == null && url.port in setOf(-1, 443)
}

/** No credentials, cookies, document text or device-specific identifiers are sent with model requests. */
class ModelSource {
    private fun <T> request(
        url: String, offset: Long = 0, head: Boolean = false, read: (HttpsURLConnection) -> T,
    ): T {
        var next = URL(url)
        repeat(5) {
            val hf = url.startsWith(HF_SOURCE)
            val file = hf || url.startsWith(SOURCE)
            require(if (file) validDownload(next, hf) else next.toString() in setOf(API, PAGE, HF_API))
            val conn = next.openConnection() as HttpsURLConnection
            try {
                conn.instanceFollowRedirects = false
                conn.connectTimeout = 12_000
                conn.readTimeout = 18_000
                conn.useCaches = false
                conn.setRequestProperty("User-Agent", "VideoVoice-Android/1.1")
                conn.setRequestProperty("Accept-Encoding", "identity")
                if (head) conn.requestMethod = "HEAD"
                if (offset > 0) conn.setRequestProperty("Range", "bytes=$offset-")
                when (conn.responseCode) {
                    200, 206 -> return read(conn)
                    301, 302, 303, 307, 308 -> {
                        require(file)
                        next = URL(next, conn.getHeaderField("Location") ?: throw IOException())
                    }
                    else -> throw IOException("HTTP ${conn.responseCode}")
                }
            } finally {
                conn.disconnect()
            }
        }
        throw IOException("Too many redirects")
    }

    private fun metadata(url: String, progress: Progress) = request(url) { connection ->
        require(connection.responseCode == 200)
        val buffer = ByteArray(32 * 1024)
        val bytes = ByteArrayOutputStream()
        connection.inputStream.use { stream ->
            while (true) {
                progress("正在检查模型更新", 0, 0)
                val n = stream.read(buffer)
                if (n < 0) break
                require(bytes.size() + n <= 6 * MIB)
                bytes.write(buffer, 0, n)
            }
        }
        bytes.toString("UTF-8")
    }

    /** The release page also carries digests and timestamps when the public API is rate limited. */
    fun check(progress: Progress): Map<Model, Release> {
        val known = mutableMapOf<Model, Release>()
        fun attempt(read: () -> List<Release>) {
            try {
                read().forEach { release ->
                    val old = known[release.model]
                    if (old == null || release.newerThan(old)) known[release.model] = release
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Try the other official endpoint. A partial response is reported as such.
            }
        }
        attempt { parseApi(metadata(API, progress)) }
        if (known.size < Model.entries.count { !it.isQwen }) attempt {
            parsePage(metadata(PAGE, progress)) { name ->
                progress("正在核对新版大小", 0, 0)
                request(SOURCE + name, head = true) { it.contentLengthLong }
            }
        }
        attempt { parseHuggingFace(metadata(HF_API, progress)) }
        check(known.isNotEmpty()) { "无法获取有效版本信息。已安装的模型可继续离线使用。" }
        return known
    }

    fun download(release: Release, data: ModelFile, part: File, progress: Progress) {
        require(data in release.files)
        if (part.length() > data.bytes) check(part.delete())
        val offset = part.length()
        if (offset == data.bytes) return
        val hf = release.model.isQwen
        val url = if (hf) "$HF_SOURCE${release.revision}/${data.name}?download=true" else SOURCE + data.name
        val host = if (hf) "Hugging Face" else "GitHub"
        progress("正在连接 $host", offset, data.bytes)
        request(url, offset) { connection ->
            val append = validateRange(connection.responseCode, connection.getHeaderField("Content-Range"),
                connection.contentLengthLong, offset, data.bytes)
            connection.inputStream.use { input ->
                val title = if (data.name == TOKENIZER) "正在下载共享组件" else "正在下载模型"
                copyPackage(input, part, if (append) offset else 0L, data.bytes, title, progress)
            }
        }
    }
}

internal fun validateRange(status: Int, range: String?, size: Long, offset: Long, total: Long): Boolean {
    val append = status == 206
    require((append && range == "bytes $offset-${total - 1}/$total") || (status == 200 && range == null)) {
        "下载位置不匹配，请清除下载缓存后重试。"
    }
    val expected = total - if (append) offset else 0L
    require(size == -1L || size == expected) { "下载大小不符，请先检查更新。" }
    return append
}

internal fun copyPackage(
    input: InputStream, dest: File, offset: Long, limit: Long, title: String, progress: Progress,
    exact: Boolean = true,
) {
    val buffer = ByteArray(128 * 1024)
    var size = offset
    java.io.FileOutputStream(dest, offset > 0).use { output ->
        while (true) {
            progress(title, size, limit)
            val n = input.read(buffer)
            if (n < 0) break
            size += n
            require(size <= limit) { "文件过大，请确认所选模型包。" }
            output.write(buffer, 0, n)
        }
    }
    check(!exact || size == limit) { "模型包不完整，请重试。" }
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
