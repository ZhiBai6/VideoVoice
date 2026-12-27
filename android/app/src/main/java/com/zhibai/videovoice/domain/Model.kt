package com.zhibai.videovoice.domain

import java.time.Instant
import java.security.MessageDigest
import java.util.Locale

/** Only known speech families can supply data. A feed cannot choose URLs, paths or execution settings. */
enum class Model(
    val key: String,
    val title: String,
    val description: String,
    val filename: String,
    val workingSpaceMiB: Long,
) {
    SMALL("kokoro-int8", "Kokoro 量化版", "100 种中英文音色 · 较省内存", "model.int8.onnx", 230),
    MELO("melo", "MeloTTS", "中英混读 · 单一女声", "model.onnx", 210),
    FULL("kokoro", "Kokoro 全精度版", "100 种中英文音色 · 内存占用较高", "model.onnx", 455),
    QWEN("qwen", "千问 · 预设音色", "Qwen3-TTS 0.6B · 9 种音色", "qwen-talker-0.6b-customvoice-Q8_0.gguf", 0),
    CLONE("clone", "千问 · 音色克隆", "Qwen3-TTS 0.6B Base · 个人音色", "qwen-talker-0.6b-base-Q8_0.gguf", 0);

    val isQwen get() = this == QWEN || this == CLONE

    val required: Set<String> get() = if (isQwen) setOf(filename, TOKENIZER) else if (this == MELO) {
        setOf(filename, "tokens.txt", "lexicon.txt", "date.fst", "phone.fst", "number.fst", "LICENSE")
    } else {
        setOf(filename, "tokens.txt", "lexicon-zh.txt", "lexicon-us-en.txt", "voices.bin", "LICENSE",
            "espeak-ng-data/phondata", "date-zh.fst", "phone-zh.fst", "number-zh.fst")
    }

    companion object {
        fun byKey(key: String) = entries.firstOrNull { it.key == key }

        fun forArchive(name: String): Model? = when {
            name == QWEN.filename -> QWEN
            name == CLONE.filename -> CLONE
            name == "vits-melo-tts-zh_en.tar.bz2" -> MELO
            Regex("""kokoro-int8-multi-lang-v1_[1-9]\d?\.tar\.bz2""").matches(name) -> SMALL
            Regex("""kokoro-multi-lang-v1_[1-9]\d?\.tar\.bz2""").matches(name) -> FULL
            else -> null
        }
    }
}

const val MIB = 1024L * 1024
const val TOKENIZER = "qwen-tokenizer-12hz-Q8_0.gguf"
fun sizeText(bytes: Long) = String.format(Locale.ROOT, "%.1f MiB", bytes.toDouble() / MIB)

data class ModelFile(val name: String, val bytes: Long, val digest: String) {
    init {
        require(digest.matches(Regex("[0-9a-f]{64}")))
        val max = when {
            name == TOKENIZER -> 480L
            Model.forArchive(name)?.isQwen == true -> 1400L
            Model.forArchive(name) == Model.FULL -> 720L
            else -> 340L
        }
        require(bytes in 1..max * MIB)
    }
}

data class Release(
    val archive: String, val bytes: Long, val digest: String, val published: Instant,
    val revision: String = "", val codec: ModelFile? = null,
) {
    val model = requireNotNull(Model.forArchive(archive)) { "不支持的模型系列。" }
    val files = listOfNotNull(codec, ModelFile(archive, bytes, digest))
    val identity = if (codec == null) digest else MessageDigest.getInstance("SHA-256")
        .digest((digest + codec.digest).toByteArray()).joinToString("") { "%02x".format(it) }
    val folder = archive.removeSuffix(".tar.bz2")
    private val generation = if (model == Model.MELO || model.isQwen) 0 else folder.substringAfterLast('_').toInt()
    val version: String get() {
        val date = published.toString().take(10)
        return when {
            model.isQwen -> "Q8 · $date"
            model == Model.MELO -> date
            else -> "1.$generation · $date"
        }
    }

    init {
        if (model.isQwen) {
            require(revision.matches(Regex("[a-f0-9]{40}")) && codec?.name == TOKENIZER)
        } else require(revision.isEmpty() && codec == null)
    }

    fun newerThan(installed: Release): Boolean {
        require(model == installed.model)
        return identity != installed.identity && (generation > installed.generation ||
            generation == installed.generation && published > installed.published)
    }

    fun encode() = "$archive\t$bytes\t$digest\t$published" +
        (codec?.let { "\t$revision\t${it.bytes}\t${it.digest}" } ?: "")

    companion object {
        fun decode(line: String): Release {
            val parts = line.split('\t')
            require(parts.size == 4 || parts.size == 7)
            val codec = if (parts.size == 7) ModelFile(TOKENIZER, parts[5].toLong(), parts[6]) else null
            return Release(parts[0], parts[1].toLong(), parts[2], Instant.parse(parts[3]), parts.getOrNull(4).orEmpty(), codec)
        }
    }
}

// Offline catalog entries contain metadata only. No model data is included in the APK.
private const val QWEN_REV = "b7ee2e8c7459c3bea99da23e3d178125a7d1713c"
private val codec = ModelFile(TOKENIZER, 291150624, "1883beeed99348fc35e23dd225e9082f93f6f8c109330a33d935baa8acdbfd94")
// The archive names stayed the same when upstream repacked both Kokoro variants.
// Still recognize the files distributed for 1.1.0 during offline import.
internal val previousKokoro = listOf(
    Release("kokoro-int8-multi-lang-v1_1.tar.bz2", 147052523,
        "259c9c8bc906d6078e4e0570421885dabb68b539c2f970fcbb890a58eeaf3e9c", Instant.parse("2026-10-26T09:09:58Z")),
    Release("kokoro-multi-lang-v1_1.tar.bz2", 364855331,
        "b78e1ac42b852e839cceaafbe88f66806bf5860992d1d7b9a3f2ad1198427aed", Instant.parse("2026-10-26T09:09:44Z")),
)
val initialCatalog = listOf(
    Release("kokoro-int8-multi-lang-v1_1.tar.bz2", 147082503,
        "6ea79a9e7384721688b715d0fd4075a057559ca98e82b17760ead993918c777c", Instant.parse("2026-12-26T14:31:28Z")),
    Release("vits-melo-tts-zh_en.tar.bz2", 167218472,
        "826530766943389dad1512371db97997f51676922039268178105d79b5db8217", Instant.parse("2026-12-22T08:34:42Z")),
    Release("kokoro-multi-lang-v1_1.tar.bz2", 364828737,
        "6875844c082121da6e448dcb1e7f22f579042589e48611907a7d4913e88bed62", Instant.parse("2026-12-26T14:30:59Z")),
    Release(Model.QWEN.filename, 968588544, "4eb38675c736ed6ac72012846ac8d6ef80e5af8bc05726870f0b3a6569588519",
        Instant.parse("2026-09-09T15:05:30Z"), QWEN_REV, codec),
    Release(Model.CLONE.filename, 992615488, "d54dbaf10591421fa764ed630d764efa717ae40cd959bd48c66d4eb1af226426",
        Instant.parse("2026-09-09T15:05:30Z"), QWEN_REV, codec),
).associateBy { it.model }

fun latestCatalog(releases: Collection<Release>): Map<Model, Release> {
    val result = initialCatalog.toMutableMap()
    for (release in releases) {
        if (release.newerThan(result.getValue(release.model))) result[release.model] = release
    }
    return result
}
