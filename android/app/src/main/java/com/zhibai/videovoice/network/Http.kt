package com.zhibai.videovoice.network

import com.zhibai.videovoice.BuildConfig
import com.zhibai.videovoice.domain.MIB
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.URL
import javax.net.ssl.HttpsURLConnection

typealias Progress = (String, Long, Long) -> Unit

enum class DownloadRoute(val title: String) {
    AUTO("自动"), PRIMARY("镜像 1"), SECONDARY("镜像 2"), DIRECT("原站")
}

private val githubMirrors = listOf("gh-proxy.com", "ghproxy.net")
private val hfMirrors = listOf("hf-mirror.net", "hf-mirror.com")
private val githubHosts = setOf("github.com", "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com", "objects.githubusercontent.com")
private val metadataHosts = setOf("github.com", "api.github.com", "huggingface.co",
    githubMirrors.first(), hfMirrors.first())

internal fun validDownload(url: URL, huggingFace: Boolean = false): Boolean {
    val allowed = if (huggingFace) {
        url.host in hfMirrors || url.host == "huggingface.co" || url.host.endsWith(".cdn.hf.co") ||
            url.host == "cas-bridge.xethub.hf.co" || url.host == "cdn-lfs.huggingface.co"
    } else url.host in githubHosts || url.host in githubMirrors
    return allowed && url.protocol == "https" && url.userInfo == null && url.port in setOf(-1, 443) && url.ref == null
}

// Only project-defined original URLs enter this mapping. The server never supplies a proxy or file URL.
internal fun downloadUrls(original: String, route: DownloadRoute): List<String> {
    val mirrors = when {
        original.startsWith("https://github.com/") || original.startsWith("https://api.github.com/") ->
            githubMirrors.map { "https://$it/$original" }
        original.startsWith("https://huggingface.co/") ->
            hfMirrors.map { original.replaceFirst("https://huggingface.co/", "https://$it/") }
        else -> throw IllegalArgumentException("不支持的下载地址。")
    }
    return when (route) {
        DownloadRoute.AUTO -> mirrors + original
        DownloadRoute.PRIMARY -> listOf(mirrors.first())
        DownloadRoute.SECONDARY -> listOf(mirrors.last())
        DownloadRoute.DIRECT -> listOf(original)
    }
}

/** Only user-triggered requests. No login, text, audio or device identifiers. */
internal fun <T> request(
    url: String, offset: Long = 0, head: Boolean = false, metadata: Boolean = false,
    read: (HttpsURLConnection) -> T,
): T {
    var next = URL(url)
    val hf = next.host == "huggingface.co" || next.host in hfMirrors
    repeat(5) {
        if (metadata) {
            require(next.host in metadataHosts && next.protocol == "https" && next.userInfo == null &&
                next.port in setOf(-1, 443))
        } else require(validDownload(next, hf))
        val conn = next.openConnection() as HttpsURLConnection
        try {
            conn.instanceFollowRedirects = false
            conn.connectTimeout = if (metadata) 5_000 else 10_000
            conn.readTimeout = if (metadata) 9_000 else 24_000
            conn.useCaches = false
            conn.setRequestProperty("User-Agent", "VideoVoice-Android/${BuildConfig.VERSION_NAME}")
            conn.setRequestProperty("Accept-Encoding", "identity")
            if (head) conn.requestMethod = "HEAD"
            if (offset > 0) conn.setRequestProperty("Range", "bytes=$offset-")
            when (val status = conn.responseCode) {
                200, 206 -> return read(conn)
                301, 302, 303, 307, 308 -> {
                    require(!metadata)
                    next = URL(next, conn.getHeaderField("Location") ?: throw IOException())
                }
                else -> throw IOException("HTTP $status")
            }
        } finally {
            conn.disconnect()
        }
    }
    throw IOException("Too many redirects")
}

internal fun metadata(url: String, title: String, progress: Progress): String {
    progress(title, 0, 0)
    return request(url, metadata = true) { connection ->
        require(connection.responseCode == 200)
        val buffer = ByteArray(32 * 1024)
        val bytes = ByteArrayOutputStream()
        connection.inputStream.use { stream ->
            while (true) {
                progress(title, 0, 0)
                val n = stream.read(buffer)
                if (n < 0) break
                require(bytes.size() + n <= 6 * MIB)
                bytes.write(buffer, 0, n)
            }
        }
        bytes.toString("UTF-8")
    }
}
