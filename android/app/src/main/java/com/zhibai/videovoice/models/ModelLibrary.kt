package com.zhibai.videovoice.models

import com.zhibai.videovoice.domain.*
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream
import java.io.File
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest

data class VoiceFiles(val model: File, val codec: File? = null)
typealias Probe = (Model, VoiceFiles) -> Unit

data class Inventory(
    val installed: Map<Model, Release> = emptyMap(),
    val available: Map<Model, Release> = initialCatalog,
    val partial: Map<Model, Long> = emptyMap(),
) {
    fun hasUpdate(model: Model) = installed[model]?.let { available.getValue(model).newerThan(it) } == true
    fun downloadBytes(release: Release): Long {
        val used = installed.values.flatMap { it.files }.toSet()
        return (release.files.filterNot { it in used }.sumOf { it.bytes } -
            (partial[release.model] ?: 0L)).coerceAtLeast(0L)
    }
}

/** All mutations, including native model probes, run on the studio's single worker thread. */
class ModelLibrary(private val root: File) {
    private val cache = File(root, "catalog")
    private val incoming = File(root, "import.part")
    private fun slot(model: Model) = File(root, model.key)
    private fun pointer(model: Model) = File(slot(model), "current")
    private fun partial(file: ModelFile) = File(root, "${file.digest}.part")
    private fun folder(release: Release) = File(slot(release.model), release.identity)
    private fun shared(data: ModelFile) = File(root, "${data.digest}.gguf")
    fun filesFor(release: Release): VoiceFiles = if (release.model.isQwen) {
        VoiceFiles(shared(release.files.last()), shared(checkNotNull(release.codec)))
    } else VoiceFiles(File(folder(release), release.model.filename))

    private fun readInstalled(model: Model): Release? = runCatching {
        val release = Release.decode(pointer(model).readText())
        require(release.model == model)
        if (model.isQwen) {
            check(release.files.all { shared(it).length() == it.bytes })
        } else {
            val dir = folder(release)
            check(model.required.all { File(dir, it).length() > 0 })
            check(File(dir, ".lengths").readLines() == lengths(dir, model))
        }
        release
    }.getOrNull()

    private fun lengths(dir: File, model: Model) =
        model.required.sorted().map { "$it\t${File(dir, it).length()}" }

    private fun replace(file: File, text: String) {
        val pending = File(file.parentFile, "${file.name}.tmp")
        pending.outputStream().use { stream ->
            stream.write(text.toByteArray())
            stream.fd.sync()
        }
        Files.move(pending.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
    }

    fun inventory(): Inventory {
        val installed = Model.entries.mapNotNull { readInstalled(it) }.associateBy { it.model }
        val cached = runCatching { cache.readLines().map { Release.decode(it) } }.getOrDefault(emptyList())
        val available = latestCatalog(cached + installed.values)
        val parts = available.mapValues { (_, release) ->
            release.files.sumOf { partial(it).length().coerceAtMost(it.bytes) }
        }.filterValues { it > 0 }
        return Inventory(installed, available, parts)
    }

    fun open(): Inventory {
        check(root.isDirectory || root.mkdirs()) { "无法创建模型目录。" }
        incoming.delete()
        val state = inventory()
        Model.entries.forEach { model ->
            File(slot(model), ".staging").deleteRecursively()
            // A killed update may have left an unreferenced version next to the last committed one.
            if (model in state.installed || !pointer(model).exists()) pruneVersions(model, state.installed[model])
        }
        pruneDownloads(state)
        pruneShared()
        return state
    }

    // Reference membership follows both committed model manifests. No hard links are required.
    private fun pruneShared() {
        val keep = mutableSetOf<File>()
        for (model in listOf(Model.QWEN, Model.CLONE)) {
            if (!pointer(model).isFile) continue
            val release = runCatching { Release.decode(pointer(model).readText()) }.getOrNull() ?: return
            keep.addAll(release.files.map(::shared))
        }
        root.listFiles().orEmpty().filter {
            it !in keep && it.name.matches(Regex("""[a-f0-9]{64}\.gguf"""))
        }.forEach { it.delete() }
    }

    private fun pruneVersions(model: Model, keep: Release?) {
        slot(model).listFiles().orEmpty().filter {
            it.name != keep?.identity && it.name.matches(Regex("[0-9a-f]{64}"))
        }.forEach { it.deleteRecursively() }
    }

    private fun pruneDownloads(state: Inventory) {
        val keep = (state.available.values + initialCatalog.values).flatMap { it.files }.map(::partial)
        root.listFiles().orEmpty().filter {
            it !in keep && it.name.matches(Regex("""[0-9a-f]{64}\.part"""))
        }.forEach { it.delete() }
    }

    fun recordCheck(found: Collection<Release>) {
        val releases = latestCatalog(inventory().available.values + found)
        replace(cache, releases.values.joinToString("\n") { it.encode() })
        pruneDownloads(inventory())
    }

    fun clearDownload(model: Model) {
        inventory().available.getValue(model).files.forEach { data ->
            val file = partial(data)
            check(!file.exists() || file.delete()) { "清除下载缓存失败。" }
        }
    }

    fun remove(model: Model) {
        check(slot(model).deleteRecursively()) { "移除模型失败，请重试。" }
        if (model.isQwen) pruneShared()
    }

    // Deliberately use currently free space, without counting other apps' reclaimable caches.
    @Suppress("UsableSpace")
    private fun space(bytes: Long) {
        check(root.usableSpace >= bytes + 32 * MIB) { "空间不足，至少需要 ${sizeText(bytes + 32 * MIB)} 可用空间。" }
    }

    fun download(release: Release, progress: Progress, probe: Probe) {
        val state = inventory()
        space(state.downloadBytes(release) + release.model.workingSpaceMiB * MIB)
        for (data in release.files) {
            if (installedFile(state, data) == null) ModelSource().download(release, data, partial(data), progress)
        }
        finish(release, progress, probe)
    }

    private fun installedFile(state: Inventory, data: ModelFile) = state.installed.values.firstOrNull {
        it.model.isQwen && data in it.files
    }?.let { shared(data) }

    private fun finish(release: Release, progress: Progress, probe: Probe) {
        val state = inventory()
        val files = release.files.associateWith { data ->
            installedFile(state, data) ?: partial(data).also { file ->
                check(file.length() == data.bytes) { "模型文件不完整，请继续下载。" }
                if (sha256(file, progress) != data.digest) {
                    file.delete()
                    error("模型校验失败，已清除错误文件。请检查更新后重试。")
                }
            }
        }
        install(release, files, progress, probe)
        release.files.forEach { partial(it).delete() }
    }

    /** Local files are matched by content, including files renamed by Android's document picker. */
    fun importPackage(input: InputStream, length: Long, progress: Progress, probe: Probe): String {
        val state = inventory()
        val allowed = (state.available.values + initialCatalog.values + state.installed.values).distinct()
        val files = allowed.flatMap { it.files }
        val largest = files.maxOf { it.bytes }
        require(length <= 0 || files.any { it.bytes == length }) {
            "模型包大小不匹配。请选择官方 .tar.bz2 或 GGUF 原文件，新版本请先检查更新。"
        }
        val limit = if (length > 0) length else largest
        if (length > 0) space(length)
        try {
            copyPackage(input, incoming, 0, limit, "正在读取模型包", progress, exact = length > 0)
            val digest = sha256(incoming, progress)
            val data = files.firstOrNull { it.digest == digest && it.bytes == incoming.length() }
                ?: error("未通过模型校验。请选择完整的官方文件，新版本请先检查更新。")
            if (installedFile(state, data) == null) {
                Files.move(incoming.toPath(), partial(data).toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
            val ready = allowed.filter { release ->
                data in release.files && state.installed[release.model]?.let { release.newerThan(it) } != false &&
                    release.files.all { installedFile(state, it) != null || partial(it).length() == it.bytes }
            }.distinctBy { it.model }
            if (ready.isEmpty()) {
                if (installedFile(state, data) != null || state.installed.values.any { data in it.files }) {
                    partial(data).delete()
                    return "此文件已安装。"
                }
                if (data.name == TOKENIZER) return "已校验共享组件，请再导入千问的预设或克隆模型。"
                if (allowed.any { release ->
                    release.digest == digest && release.model.isQwen &&
                        state.installed[release.model]?.let { release.newerThan(it) } != false
                })
                    return "已校验千问模型，请再导入 $TOKENIZER。"
                partial(data).delete()
                return "已保留当前较新的模型。"
            }
            ready.forEach { finish(it, progress, probe) }
            return ready.joinToString("、") { it.model.title } + " 已导入，可断网使用。"
        } finally {
            incoming.delete()
        }
    }

    // No change to the active pointer until extraction, format checks and real speech all succeed.
    private fun install(release: Release, files: Map<ModelFile, File>, progress: Progress, probe: Probe) {
        val model = release.model
        val old = readInstalled(model)
        if (old != null) {
            require(old.identity != release.identity) { "已安装相同版本，直接选择使用即可。" }
            require(release.newerThan(old)) { "已安装的版本较新，保留当前模型。" }
        }
        space(model.workingSpaceMiB * MIB)
        if (model.isQwen) {
            progress(if (model == Model.CLONE) "正在验证克隆引擎" else "正在测试千问配音", 0, 0)
            probe(model, VoiceFiles(files.getValue(release.files.last()), files.getValue(checkNotNull(release.codec))))
            progress("正在保存模型", 0, 0)
            slot(model).mkdirs()
            files.forEach { (data, source) ->
                if (source != shared(data)) Files.move(source.toPath(), shared(data).toPath(),
                    StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
            }
            replace(pointer(model), release.encode())
            pruneShared()
            return
        }
        val staging = File(slot(model), ".staging")
        val dest = folder(release)
        check(staging.deleteRecursively() && staging.mkdirs()) { "无法准备模型目录。" }
        try {
            unpack(files.values.single(), staging, release, progress)
            File(staging, ".lengths").writeText(lengths(staging, model).joinToString("\n"))
            progress("正在测试离线配音", 0, 0)
            probe(model, VoiceFiles(File(staging, model.filename)))
            progress("正在保存模型", 0, 0)
            check(dest.deleteRecursively() && staging.renameTo(dest)) { "无法保存模型，请重试。" }
            replace(pointer(model), release.encode())
            pruneVersions(model, release)
        } finally {
            staging.deleteRecursively()
        }
    }
}

internal fun sha256(file: File, progress: Progress): String {
    val hash = MessageDigest.getInstance("SHA-256")
    val bytes = ByteArray(128 * 1024)
    val length = file.length()
    var total = 0L
    file.inputStream().use { stream ->
        while (true) {
            progress("正在校验模型", total, length)
            val n = stream.read(bytes)
            if (n < 0) break
            hash.update(bytes, 0, n)
            total += n
        }
    }
    return hash.digest().joinToString("") { "%02x".format(it) }
}

internal fun unpack(archive: File, dir: File, release: Release, progress: Progress) {
    val model = release.model
    val prefix = release.folder + "/"
    val required = model.required
    val buffer = ByteArray(128 * 1024)
    var count = 0
    var expanded = 0L
    val limit = model.workingSpaceMiB * MIB
    progress("正在解压 ${model.title}", 0, release.bytes)
    archive.inputStream().buffered(128 * 1024).use { stream ->
        val compressed = BZip2CompressorInputStream(stream)
        TarArchiveInputStream(compressed).use { tar ->
            while (true) {
                val entry = tar.nextEntry ?: break
                require(++count <= 3000 && entry.isCheckSumOK && entry.name.startsWith(prefix))
                require(!entry.isSymbolicLink && !entry.isLink && !entry.isSparse && !entry.isBlockDevice &&
                    !entry.isCharacterDevice && !entry.isFIFO) { "不支持的模型包结构。" }
                if (entry.isDirectory) continue
                val name = entry.name.removePrefix(prefix)
                require(entry.isFile && name.length in 1..260 && '\\' !in name && ':' !in name &&
                    name.split('/').none { it.isBlank() || it == "." || it == ".." }) { "模型包包含无效路径。" }
                require(entry.size in 0..(limit - expanded)) { "解压大小异常。" }
                expanded += entry.size
                val save = name in required || (model != Model.MELO && name.startsWith("espeak-ng-data/"))
                val target = File(dir, name)
                if (save) {
                    require(!target.exists())
                    target.parentFile?.mkdirs()
                }
                (if (save) target.outputStream() else null).use { out ->
                    var written = 0L
                    while (true) {
                        progress("正在解压 ${model.title}", compressed.compressedCount, release.bytes)
                        val n = tar.read(buffer)
                        if (n < 0) break
                        written += n
                        require(written <= entry.size)
                        out?.write(buffer, 0, n)
                    }
                    require(written == entry.size)
                }
            }
        }
    }
    require(required.all { File(dir, it).length() > 0 }) { "模型文件不完整，已保留原有版本。" }
}
