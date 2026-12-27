package com.zhibai.videovoice

import android.content.ContextWrapper
import android.os.Build
import androidx.core.content.FileProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.network.sha256
import com.zhibai.videovoice.updates.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files

@RunWith(AndroidJUnit4::class)
class UpdatesTest {
    private fun entry(version: String): JSONObject {
        val asset = JSONObject().put("state", "uploaded").put("name", "VideoVoice-$version-android.apk")
            .put("size", 69_340_296L).put("digest", "sha256:" + "a".repeat(64))
            .put("browser_download_url", "https://untrusted.invalid/must-not-be-used")
        return JSONObject().put("tag_name", "android-v$version").put("draft", false).put("prerelease", false)
            .put("assets", JSONArray().put(asset))
    }

    @Test fun ignoresWindowsDraftPreviewAndArbitraryUrls() {
        val feed = JSONArray().put(entry("9.0.0").put("tag_name", "v9.0.0"))
            .put(entry("3.0.0").put("draft", true))
            .put(entry("3.0.1").put("prerelease", true)).put(entry("4.0.0-rc"))
            .put(entry("1.10.0")).put(entry("1.2.0"))
        val release = parseAndroidRelease(feed.toString())
        assertEquals("1.10.0", release.version)
        assertEquals("https://github.com/ZhiBai6/VideoVoice/releases/download/android-v1.10.0/VideoVoice-1.10.0-android.apk", release.url)
        assertEquals("a".repeat(64), release.digest)
    }

    @Test fun missingOrUnverifiedPackagesAreNotReportedAsCurrent() {
        for ((field, bad) in listOf("name" to "../app.apk", "state" to "starter", "size" to 0,
            "size" to 900_000_000, "digest" to "sha256:broken")) {
            val item = entry("2.0.0")
            item.getJSONArray("assets").getJSONObject(0).put(field, bad)
            assertThrows(IllegalArgumentException::class.java) {
                parseAndroidRelease(JSONArray().put(item).put(entry("1.1.0")).toString())
            }
        }
        assertThrows(IllegalArgumentException::class.java) { parseAndroidRelease("[]") }
    }

    @Test @Suppress("DEPRECATION")
    fun verifiesRealApkBeforeSavingAndRejectsWrongPackageOrMissingSigner() {
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        val dir = Files.createTempDirectory(app.cacheDir.toPath(), "vv-update-").toFile()
        val context = object : ContextWrapper(app) {
            override fun getCacheDir() = dir
        }
        val destination = File(app.filesDir, "takes").apply { mkdirs() }
        val out = File.createTempFile("vv-update-", ".apk", destination)
        val ignore: (String, Long, Long) -> Unit = { _, _, _ -> }
        try {
            val apk = File(app.applicationInfo.sourceDir)
            val release = AndroidRelease(BuildConfig.VERSION_NAME, apk.length(), sha256(apk, ignore))
            val cached = File(dir, "app-update/${release.digest}.apk")
            // A real, signed APK from this device. Only the test's installed metadata is older.
            fun installed(flags: Int) = app.packageManager.getPackageInfo(app.packageName, flags).apply {
                versionName = "1.1.0"
                if (Build.VERSION.SDK_INT >= 28) longVersionCode = 2 else versionCode = 2
            }
            val store = ApkStore(context) { installed(signingFlags) }
            apk.copyTo(cached)
            store.download(release, ignore)
            assertEquals(0L, out.length())
            store.save(release, FileProvider.getUriForFile(app, "${app.packageName}.share", out))
            assertEquals(release.digest, sha256(out, ignore))
            assertFalse(cached.exists())
            for (bad in listOf(installed(0), installed(signingFlags).apply { packageName = "other" },
                app.packageManager.getPackageInfo(app.packageName, signingFlags).apply { versionName = "1.1.0" })) {
                apk.copyTo(cached)
                assertThrows(IllegalStateException::class.java) { ApkStore(context) { bad }.download(release, ignore) }
                assertFalse(cached.exists())
            }
        } finally {
            out.delete()
            dir.deleteRecursively()
        }
    }
}
