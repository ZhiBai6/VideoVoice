package com.zhibai.videovoice.network

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.CancellationException

internal fun downloadVerified(
    original: String, route: DownloadRoute, part: File, bytes: Long, digest: String,
    kind: String, progress: Progress,
) {
    val urls = downloadUrls(original, route)
    transferVerified(urls, part, bytes, digest, kind, progress) { url, offset ->
        val host = URL(url).host
        progress("正在连接 $host", offset, bytes)
        request(url, offset) { connection ->
            val type = connection.contentType.orEmpty().lowercase()
            require(!type.startsWith("text/html") && !type.startsWith("application/json"))
            val append = validateRange(connection.responseCode, connection.getHeaderField("Content-Range"),
                connection.contentLengthLong, offset, bytes)
            connection.inputStream.use { stream ->
                copyPackage(stream, part, if (append) offset else 0L, bytes, "下载$kind · $host", progress)
            }
        }
    }
}

// Re-read the offset after each failure. Only a verified complete file may leave this function.
internal fun transferVerified(
    urls: List<String>, part: File, bytes: Long, digest: String, kind: String, progress: Progress,
    transfer: (String, Long) -> Unit,
) {
    fun valid(): Boolean {
        if (part.length() < bytes) return false
        if (part.length() == bytes && sha256(part, progress, kind) == digest) return true
        check(part.delete()) { "无法清除损坏的文件，请检查存储空间。" }
        return false
    }
    if (valid()) return
    var reason = "连接失败"
    for (url in urls) {
        val offset = part.length()
        try {
            transfer(url, offset)
        } catch (e: CancellationException) {
            throw e
        } catch (_: IOException) {
            reason = "连接中断或存储空间不足"
        } catch (_: IllegalArgumentException) {
            reason = "下载地址、文件大小或续传位置不匹配"
        } catch (_: IllegalStateException) {
            reason = "文件不完整"
        }
        if (part.length() >= bytes) {
            if (valid()) return
            reason = "文件未通过 SHA-256 校验"
        }
        if (url != urls.last()) progress("正在切换下载线路", part.length(), bytes)
    }
    val tip = if (kind == "安装包") "请稍后重新检查应用更新。" else "可切换下载线路、检查模型更新或本地导入。"
    error("${kind}下载失败，$reason。$tip")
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
            require(size <= limit) { "文件超过预期大小。" }
            output.write(buffer, 0, n)
        }
    }
    check(!exact || size == limit) { "文件不完整，请重试。" }
}

internal fun sha256(file: File, progress: Progress, kind: String = "模型"): String {
    val hash = MessageDigest.getInstance("SHA-256")
    val bytes = ByteArray(128 * 1024)
    val length = file.length()
    var total = 0L
    file.inputStream().use { stream ->
        while (true) {
            progress("正在校验$kind", total, length)
            val n = stream.read(bytes)
            if (n < 0) break
            hash.update(bytes, 0, n)
            total += n
        }
    }
    return hash.digest().joinToString("") { "%02x".format(it) }
}
