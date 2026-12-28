package com.zhibai.videovoice

import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.models.*
import com.zhibai.videovoice.network.*
import org.apache.commons.compress.archivers.tar.TarArchiveEntry
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorOutputStream
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.URL
import java.security.MessageDigest
import java.time.Instant
import java.util.concurrent.CancellationException

class ModelLibraryTest {
    @get:Rule val temp = TemporaryFolder()
    private val progress: Progress = { _, _, _ -> }
    private val probe: Probe = { _, files -> check(files.model.length() > 0) }
    private val stamp = Instant.parse("2027-01-01T00:00:00Z")

    private fun hash(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(it) }

    private fun archive(version: Int, bad: String? = null): Pair<Release, ByteArray> {
        val melo = initialCatalog.getValue(Model.MELO)
        val buffer = ByteArrayOutputStream()
        TarArchiveOutputStream(BZip2CompressorOutputStream(buffer)).use { tar ->
            for (name in Model.MELO.required + listOfNotNull(bad)) {
                val entry = TarArchiveEntry("${melo.folder}/$name")
                entry.size = 1
                tar.putArchiveEntry(entry)
                tar.write(byteArrayOf(version.toByte()))
                tar.closeArchiveEntry()
            }
        }
        val body = buffer.toByteArray()
        return melo.copy(bytes = body.size.toLong(), digest = hash(body),
            published = stamp.plusSeconds(version.toLong())) to body
    }

    private fun ModelLibrary.load(bytes: ByteArray, inspect: Probe = probe) =
        importPackage(bytes.inputStream(), bytes.size.toLong(), progress, inspect)

    @Test fun emptyInstallAndManualChecksNeverDownloadModels() {
        val dir = temp.newFolder()
        val library = ModelLibrary(dir)
        assertTrue(library.open().installed.isEmpty())
        assertTrue(dir.listFiles()!!.isEmpty())
        assertEquals(Model.entries.toSet(), initialCatalog.keys)
        for (release in initialCatalog.values) assertEquals(release, Release.decode(release.encode()))
        val (next, _) = archive(1)
        library.recordCheck(listOf(next))
        assertEquals(next, ModelLibrary(dir).open().available[Model.MELO])
        assertEquals(listOf("catalog"), dir.list()!!.toList())
    }

    @Test fun updateRequiresConfirmationAndPreservesOldVersionOnFailureOrCancellation() {
        val dir = temp.newFolder()
        val lib = ModelLibrary(dir)
        lib.open()
        val (first, old) = archive(1)
        val (newer, next) = archive(2)
        lib.recordCheck(listOf(first))
        lib.load(old)
        assertEquals(first, lib.inventory().installed[Model.MELO])
        lib.recordCheck(listOf(newer))
        val checked = ModelLibrary(dir).open()
        assertTrue(checked.hasUpdate(Model.MELO))
        assertEquals(first, checked.installed[Model.MELO])
        assertThrows(IllegalStateException::class.java) { lib.load(next) { _, _ -> error("probe") } }
        assertEquals(first, lib.open().installed[Model.MELO])
        assertThrows(CancellationException::class.java) {
            lib.importPackage(next.inputStream(), next.size.toLong(), { stage, _, _ ->
                if (stage == "正在保存模型") throw CancellationException()
            }, probe)
        }
        assertEquals(first, lib.open().installed[Model.MELO])
        assertEquals(1, lib.filesFor(first).model.readBytes().first().toInt())
        lib.load(next)
        assertEquals(newer, lib.open().installed[Model.MELO])
        assertFalse(lib.filesFor(first).model.exists())
        lib.recordCheck(listOf(first))
        assertEquals(newer, lib.inventory().available[Model.MELO])
        assertFalse(lib.inventory().hasUpdate(Model.MELO))
    }

    @Test fun rejectsBadHashesPathsAndTruncatedMetadata() {
        val dir = temp.newFolder()
        val lib = ModelLibrary(dir)
        lib.open()
        val (item, bytes) = archive(1)
        lib.recordCheck(listOf(item))
        val corrupt = bytes.copyOf().apply { this[0] = 0 }
        assertThrows(IllegalStateException::class.java) { lib.load(corrupt) }
        assertFalse(File(dir, "import.part").exists())
        val (bad, content) = archive(2, "../outside")
        lib.recordCheck(listOf(bad))
        assertThrows(IllegalArgumentException::class.java) { lib.load(content) }
        assertFalse(File(dir, "melo/outside").exists())
        assertTrue(lib.open().installed.isEmpty())
        assertThrows(IllegalArgumentException::class.java) { Release.decode("../bad.zip\t20\t${item.digest}\t$stamp") }
        assertThrows(IllegalArgumentException::class.java) { Release.decode("model\t20") }
        assertThrows(java.time.format.DateTimeParseException::class.java) { Release.decode(item.encode().substringBeforeLast('\t') + "\tbad") }
        assertThrows(IllegalArgumentException::class.java) { item.copy(digest = "1") }
        assertThrows(IllegalArgumentException::class.java) { item.copy(bytes = Long.MAX_VALUE) }
        assertThrows(IllegalArgumentException::class.java) { item.copy(archive = "../" + item.archive) }
    }

    @Test fun resumesOnlyFromMatchingPositionsAndRequiresKnownHttpsHosts() {
        assertTrue(validateRange(206, "bytes 10-19/20", 10, 10, 20))
        assertFalse(validateRange(200, null, 20, 10, 20))
        assertThrows(IllegalArgumentException::class.java) { validateRange(206, "bytes 0-9/20", 10, 10, 20) }
        assertThrows(IllegalArgumentException::class.java) { validateRange(200, null, 21, 0, 20) }
        assertTrue(validDownload(URL("https://release-assets.githubusercontent.com/file")))
        assertTrue(validDownload(URL("https://us.aws.cdn.hf.co/file"), true))
        assertFalse(validDownload(URL("http://github.com/file")))
        assertFalse(validDownload(URL("https://github.com.evil.test/file")))
        assertFalse(validDownload(URL("https://github.com@evil.test/file")))
        assertFalse(validDownload(URL("https://github.com:8070/file")))
        val file = temp.newFile()
        file.writeText("hello")
        copyPackage("word".byteInputStream(), file, 5, 9, "copy", progress)
        assertEquals("helloword", file.readText())
        assertThrows(IllegalStateException::class.java) {
            copyPackage("bad".byteInputStream(), file, 0, 5, "copy", progress)
        }
    }

    @Test fun parsesReleasePageAndLimitsVersionsToKnownFamilies() {
        val small = initialCatalog.getValue(Model.SMALL)
        val url = "/k2-fsa/sherpa-onnx/releases/download/tts-models/"
        val html = """<li><a href="$url${small.archive}"></a>sha256:${small.digest}
            <relative-time datetime="${small.published}"></relative-time></li>"""
        assertEquals(listOf(small), parsePage(html) { error("unnecessary HEAD request") })
        assertTrue(parsePage(html.replace("v1_1", "v1_0")) { 1L }.isEmpty())
        assertTrue(parsePage(html.replace("sha256:", "no-digest:")) { 1L }.isEmpty())
        assertFalse(small.copy(published = stamp).newerThan(small))
        val newer = small.copy(archive = small.archive.replace("v1_1", "v1_2"), digest = "1".repeat(64))
        assertTrue(newer.newerThan(small))
    }

    @Test fun largeTalkersShareTheTokenizerAndDoNotOverflowDownloadSizes() {
        val preset = initialCatalog.getValue(Model.QWEN17)
        val clone = initialCatalog.getValue(Model.CLONE17)
        assertEquals(2333984928L, Inventory().downloadBytes(preset))
        assertEquals(2370598880L, Inventory().downloadBytes(clone))
        val small = initialCatalog.getValue(Model.QWEN)
        val installed = Inventory(mapOf(small.model to small))
        assertEquals(preset.bytes, installed.downloadBytes(preset))
        assertEquals(clone.bytes, installed.downloadBytes(clone))
        assertNull(Model.forArchive("qwen-talker-1.7b-base-Q4_K_M.gguf"))
        assertThrows(IllegalArgumentException::class.java) { preset.copy(bytes = 2300L * MIB + 1) }
        assertThrows(IllegalArgumentException::class.java) { small.copy(bytes = preset.bytes) }
    }

    @Test fun qwenImportOrderSharedCodecRemovalAndFailedUpgrade() {
        val dir = temp.newFolder()
        val lib = ModelLibrary(dir)
        lib.open()
        val token = "codec".toByteArray()
        val codec = ModelFile(TOKENIZER, token.size.toLong(), hash(token))
        val a = "preset weights".toByteArray()
        val b = "base weights".toByteArray()
        fun make(model: Model, bytes: ByteArray) = initialCatalog.getValue(model).copy(
            bytes = bytes.size.toLong(), digest = hash(bytes), published = stamp, codec = codec)
        val preset = make(Model.QWEN, a)
        val clone = make(Model.CLONE, b)
        val largeCustom = "1.7b custom".toByteArray()
        val largeBase = "1.7b base".toByteArray()
        val custom17 = make(Model.QWEN17, largeCustom)
        val clone17 = make(Model.CLONE17, largeBase)
        lib.recordCheck(listOf(preset, clone, custom17, clone17))
        lib.load(b)
        assertTrue(lib.inventory().installed.isEmpty())
        assertEquals(codec.bytes, lib.inventory().downloadBytes(clone))
        lib.load(token)
        assertEquals(clone, lib.inventory().installed[Model.CLONE])
        assertEquals(a.size.toLong(), lib.inventory().downloadBytes(preset))
        lib.load(a)
        assertEquals(3, dir.listFiles()!!.count { it.extension == "gguf" })
        assertEquals(lib.filesFor(clone).codec, lib.filesFor(preset).codec)
        val rev = "new voice".toByteArray()
        val replacement = make(Model.QWEN, rev).copy(published = stamp.plusSeconds(3600))
        lib.recordCheck(listOf(replacement))
        assertThrows(IllegalStateException::class.java) { lib.load(rev) { _, _ -> error("probe") } }
        assertEquals(preset, lib.open().installed[Model.QWEN])
        lib.load(rev)
        assertEquals(replacement, lib.open().installed[Model.QWEN])
        val newToken = "codec v2".toByteArray()
        val updatedWeights = "preset v3".toByteArray()
        val updated = make(Model.QWEN, updatedWeights).copy(
            codec = ModelFile(TOKENIZER, newToken.size.toLong(), hash(newToken)),
            published = stamp.plusSeconds(7200))
        lib.recordCheck(listOf(updated))
        lib.load(updatedWeights)
        assertEquals(replacement, lib.open().installed[Model.QWEN])
        assertEquals(newToken.size.toLong(), lib.inventory().downloadBytes(updated))
        lib.load(newToken)
        assertEquals(updated, lib.open().installed[Model.QWEN])
        assertArrayEquals(newToken, lib.filesFor(updated).codec!!.readBytes())
        lib.remove(Model.QWEN)
        assertEquals(mapOf(Model.CLONE to clone), lib.open().installed)
        assertArrayEquals(token, lib.filesFor(clone).codec!!.readBytes())
        lib.load(largeCustom)
        lib.load(largeBase)
        lib.remove(Model.CLONE)
        assertEquals(mapOf(Model.QWEN17 to custom17, Model.CLONE17 to clone17), lib.open().installed)
        assertEquals(3, dir.listFiles()!!.count { it.extension == "gguf" })
        lib.remove(Model.QWEN17)
        assertArrayEquals(token, lib.filesFor(clone17).codec!!.readBytes())
        assertArrayEquals(largeBase, lib.filesFor(clone17).model.readBytes())
        lib.remove(Model.CLONE17)
        assertTrue(lib.inventory().installed.isEmpty())
        assertTrue(dir.listFiles()!!.none { it.extension == "gguf" })
    }
}
