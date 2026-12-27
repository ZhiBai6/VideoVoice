package com.zhibai.videovoice.updates

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.content.pm.PackageInfoCompat
import com.zhibai.videovoice.network.*
import java.io.File

@Suppress("DEPRECATION")
internal val signingFlags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES
    else PackageManager.GET_SIGNATURES

/** The package stays private until the user selects a destination. No installation permission. */
internal class ApkStore(
    private val context: Context,
    installedInfo: () -> PackageInfo = { context.packageManager.getPackageInfo(context.packageName, signingFlags) },
) {
    private val current by lazy(installedInfo)
    private val folder = File(context.cacheDir, "app-update")
    private fun file(release: AndroidRelease) = File(folder, "${release.digest}.apk")

    fun download(release: AndroidRelease, progress: Progress) {
        require(isNewerVersion(release.version, requireNotNull(current.versionName)))
        check(folder.isDirectory || folder.mkdirs()) { "无法创建更新缓存，请检查存储空间。" }
        val apk = file(release)
        folder.listFiles()?.filter { it != apk && it.extension == "apk" }?.forEach { it.delete() }
        downloadVerified(release.url, DownloadRoute.AUTO, apk, release.bytes, release.digest, "安装包", progress)
        progress("正在验证应用签名", 0, 0)
        if (!matchesInstalledApp(apk, release.version)) {
            apk.delete()
            error("安装包的应用标识、版本或签名不匹配，已停止更新。")
        }
    }

    @Suppress("DEPRECATION")
    private fun matchesInstalledApp(apk: File, version: String): Boolean {
        val next = context.packageManager.getPackageArchiveInfo(apk.absolutePath, signingFlags) ?: return false
        fun PackageInfo.signers() = if (Build.VERSION.SDK_INT >= 28)
            signingInfo?.apkContentsSigners?.toSet().orEmpty() else signatures?.toSet().orEmpty()
        val trusted = current.signers()
        return next.packageName == current.packageName && next.versionName == version &&
            PackageInfoCompat.getLongVersionCode(next) > PackageInfoCompat.getLongVersionCode(current) &&
            trusted.isNotEmpty() && trusted == next.signers()
    }

    fun save(release: AndroidRelease, destination: Uri) {
        require(destination.scheme == "content")
        val apk = file(release)
        check(apk.length() == release.bytes && sha256(apk, { _, _, _ -> }, "安装包") == release.digest &&
            matchesInstalledApp(apk, release.version)) { "安装包已失效，请重新下载。" }
        val target = context.contentResolver.openOutputStream(destination, "wt") ?: error("无法写入所选位置。")
        target.use { output -> apk.inputStream().use { input -> input.copyTo(output, 128 * 1024) } }
        apk.delete()
    }
}
