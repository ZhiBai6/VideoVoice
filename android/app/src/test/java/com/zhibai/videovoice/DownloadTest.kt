package com.zhibai.videovoice

import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.network.*
import com.zhibai.videovoice.updates.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.CancellationException

class DownloadTest {
    @get:Rule val temp = TemporaryFolder()
    private val progress: Progress = { _, _, _ -> }
    private val content = "abcdefgh"
    private val digest = MessageDigest.getInstance("SHA-256").digest(content.toByteArray())
        .joinToString("") { "%02x".format(it) }

    @Test fun numericAndroidVersionsOnly() {
        assertTrue(isNewerVersion("1.10.0", "1.9.9"))
        assertTrue(isNewerVersion("2.0.0", "1.10.9"))
        assertFalse(isNewerVersion("1.1.1", "1.1.1"))
        assertFalse(isNewerVersion("1.1.0", "1.1.1"))
        for (bad in listOf("1.02.3", "1.2", "v2.2.2", "1.2.3-beta", "9.0.0/other", "999999999999.0.0")) {
            assertThrows(IllegalArgumentException::class.java) { isNewerVersion(bad, "1.0.0") }
        }
    }

    @Test fun everyModelAndSharedComponentHasMirrorAndOriginalRoutes() {
        val all = initialCatalog.values.flatMap { r -> r.files.map { r to it } }
        assertEquals(6, all.map { it.second }.distinct().size)
        for ((r, file) in all) {
            val original = com.zhibai.videovoice.models.modelUrl(r, file)
            val routes = downloadUrls(original, DownloadRoute.AUTO)
            val hf = r.model.isQwen
            assertEquals(if (hf) "hf-mirror.net" else "gh-proxy.com", URL(routes.first()).host)
            assertEquals(if (hf) "hf-mirror.com" else "ghproxy.net", URL(routes[1]).host)
            assertEquals(listOf(routes.first()), downloadUrls(original, DownloadRoute.PRIMARY))
            assertEquals(listOf(routes[1]), downloadUrls(original, DownloadRoute.SECONDARY))
            assertEquals(listOf(original), downloadUrls(original, DownloadRoute.DIRECT))
            assertEquals(original, routes.last())
            for (url in routes) {
                assertTrue(validDownload(URL(url), hf))
                assertTrue(url.contains("/" + file.name))
                if (hf) assertTrue(url.contains("/" + r.revision + "/"))
            }
        }
        assertFalse(validDownload(URL("https://gh-proxy.com.evil.test/file")))
        assertFalse(validDownload(URL("https://hf-mirror.net@evil.test/file"), true))
        assertFalse(validDownload(URL("https://hf-mirror.net:8081/file"), true))
        assertThrows(IllegalArgumentException::class.java) {
            downloadUrls("https://github.com.evil.test/file", DownloadRoute.AUTO)
        }
    }

    @Test fun brokenMirrorResumesAndCorruptionRestartsFromZero() {
        val part = temp.newFile()
        val offsets = mutableListOf<Long>()
        transferVerified(listOf("a", "b", "c"), part, 8, digest, "模型", progress) { url, offset ->
            offsets += offset
            when (url) {
                "a" -> { part.writeText("ab"); throw IOException() }
                "b" -> part.appendText("cdefgX")
                "c" -> part.writeText(content)
            }
        }
        assertEquals(listOf(0L, 2L, 0L), offsets)
        assertEquals(content, part.readText())
        transferVerified(listOf("a"), part, 8, digest, "模型", progress) { _, _ -> fail("缓存应可用") }
        part.writeText("abcd1234")
        transferVerified(listOf("a"), part, 8, digest, "模型", progress) { _, offset ->
            assertEquals(0L, offset)
            part.writeText(content)
        }
    }

    @Test fun cancellationDoesNotTryAnotherHostAndNetworkErrorsKeepPartialFile() {
        val part = temp.newFile()
        var attempts = 0
        assertThrows(CancellationException::class.java) {
            transferVerified(listOf("a", "b"), part, 8, digest, "模型", progress) { _, _ ->
                attempts++
                part.writeText("ab")
                throw CancellationException()
            }
        }
        assertEquals(1, attempts)
        assertThrows(IllegalStateException::class.java) {
            transferVerified(listOf("a", "b"), part, 8, digest, "模型", progress) { _, offset ->
                assertEquals(2L, offset)
                throw IOException()
            }
        }
        assertEquals("ab", part.readText())
    }

    @Test fun mirrorCannotReplaceACatalogDigest() {
        val release = initialCatalog.getValue(Model.SMALL)
        val altered = release.copy(digest = "d".repeat(64), published = release.published.plusSeconds(30))
        assertNull(com.zhibai.videovoice.models.pinnedMirrorRelease(altered))
        assertEquals(release, com.zhibai.videovoice.models.pinnedMirrorRelease(release.copy(published = release.published.plusSeconds(10))))
    }

    @Test fun oldKokoroFilesCanStillBeImportedButAreNeverOfferedAsNewDownloads() {
        assertEquals(2, previousKokoro.size)
        for (old in previousKokoro) {
            assertTrue(initialCatalog.getValue(old.model).newerThan(old))
            assertEquals(initialCatalog, latestCatalog(listOf(old)))
        }
    }
}
