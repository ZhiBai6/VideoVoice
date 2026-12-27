package com.zhibai.videovoice.updates

import com.zhibai.videovoice.domain.MIB
import com.zhibai.videovoice.network.*
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CancellationException

private const val REPOSITORY = "ZhiBai6/VideoVoice"
// /releases/latest is reserved for Windows. Order in the mixed feed is not version order.
private const val FEED = "https://api.github.com/repos/$REPOSITORY/releases?per_page=100"
private const val PREFIX = "android-v"
private val versionPattern = Regex("""(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}""")

internal fun isNewerVersion(candidate: String, current: String): Boolean {
    require(versionPattern.matches(candidate) && versionPattern.matches(current))
    for ((a, b) in candidate.split('.').zip(current.split('.'))) {
        if (a != b) return a.toInt() > b.toInt()
    }
    return false
}

data class AndroidRelease(val version: String, val bytes: Long, val digest: String) {
    init {
        require(versionPattern.matches(version))
        require(bytes in 1..256 * MIB && digest.matches(Regex("[0-9a-f]{64}")))
    }

    val fileName = "VideoVoice-$version-android.apk"
    val url = "https://github.com/$REPOSITORY/releases/download/$PREFIX$version/$fileName"
}

internal fun parseAndroidRelease(json: String): AndroidRelease {
    val rows = JSONArray(json)
    var newest: JSONObject? = null
    var version: String? = null
    for (i in 0 until rows.length()) {
        val row = rows.optJSONObject(i) ?: continue
        if (row.optBoolean("draft", true) || row.optBoolean("prerelease", true)) continue
        val tag = row.optString("tag_name")
        if (!tag.startsWith(PREFIX)) continue
        val candidate = tag.removePrefix(PREFIX)
        if (!versionPattern.matches(candidate)) continue
        if (version == null || isNewerVersion(candidate, version)) {
            newest = row
            version = candidate
        }
    }
    // An incomplete newest release must not make an older one look current.
    val assets = requireNotNull(newest?.optJSONArray("assets"))
    val name = "VideoVoice-$version-android.apk"
    val apk = (0 until assets.length()).mapNotNull { assets.optJSONObject(it) }
        .singleOrNull { it.optString("name") == name && it.optString("state") == "uploaded" }
    requireNotNull(apk)
    val hash = apk.optString("digest")
    require(hash.startsWith("sha256:"))
    return AndroidRelease(requireNotNull(version), apk.optLong("size"), hash.removePrefix("sha256:"))
}

internal fun checkAndroidRelease(progress: Progress): AndroidRelease {
    for (endpoint in listOf(FEED, downloadUrls(FEED, DownloadRoute.PRIMARY).single())) {
        try {
            val title = if (endpoint == FEED) "正在检查应用更新" else "正在通过镜像检查应用更新"
            return parseAndroidRelease(metadata(endpoint, title, progress))
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // GitHub may be unreachable or rate limited. Only fixed release URLs are ever used.
        }
    }
    error("暂时无法确认安卓版本，请检查网络后重试。仍可离线配音。")
}
