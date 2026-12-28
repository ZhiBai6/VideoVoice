package com.zhibai.videovoice.domain

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.util.Locale

const val MAX_TEXT = 10000
const val MAX_READING = 42
val SPEAKERS = 3..102
val QWEN_SPEAKERS = 110..118
private val presets = listOf("Vivian", "Serena", "安奈", "素熙", "傅叔", "京腔", "川话", "Ryan", "Aiden")

data class Profile(val id: Int, val name: String, val transcribed: Boolean, val model: Model = Model.CLONE)

fun label(id: Int, profiles: List<Profile>) = if (id >= 1000)
    profiles.firstOrNull { it.id == id }?.name ?: "音色已移除" else speakerName(id)

fun speakerName(id: Int): String {
    if (id == 103) return "中英女声"
    if (id in QWEN_SPEAKERS) return presets[id - QWEN_SPEAKERS.first]
    require(id in SPEAKERS)
    return if (id < 58) String.format(Locale.ROOT, "女声 %02d", id - 2)
    else String.format(Locale.ROOT, "男声 %02d", id - 57)
}

data class Line(
    val text: String, val speaker: Int? = null, val reading: String = "",
    val qwen: Int? = null, val personal: Int? = null, val personal17: Int? = null,
) {
    val speech get() = reading.ifBlank { text }
    val hasEdits get() = speaker != null || qwen != null || personal != null || personal17 != null || reading.isNotEmpty()
    fun assigned(model: Model?) = when (model) {
        Model.MELO -> null
        Model.QWEN, Model.QWEN17 -> qwen
        Model.CLONE -> personal
        Model.CLONE17 -> personal17
        else -> speaker
    }
    fun withVoice(model: Model?, id: Int?) = when (model) {
        Model.MELO -> this
        Model.QWEN, Model.QWEN17 -> copy(qwen = id)
        Model.CLONE -> copy(personal = id)
        Model.CLONE17 -> copy(personal17 = id)
        else -> copy(speaker = id)
    }
}

data class Settings(
    val speaker: Int = 3, val speed: Int = 100, val volume: Int = 100, val gap: Int = 250,
    val model: Model? = null, val qwen: Int = 110, val personal: Int? = null, val personal17: Int? = null,
) {
    init {
        require(speaker in SPEAKERS && speed in 65..155 && volume in 10..160 && gap in 0..2000)
        require(qwen in QWEN_SPEAKERS && (personal == null || personal >= 1000))
        require(personal17 == null || personal17 >= 1000)
    }
    val selected: Int? get() = when (model) {
        Model.MELO -> 103
        Model.QWEN, Model.QWEN17 -> qwen
        Model.CLONE -> personal
        Model.CLONE17 -> personal17
        else -> speaker
    }
    fun choose(id: Int): Settings = when (model) {
        Model.MELO -> this
        Model.QWEN, Model.QWEN17 -> copy(qwen = id)
        Model.CLONE -> copy(personal = id)
        Model.CLONE17 -> copy(personal17 = id)
        else -> copy(speaker = id)
    }
}

data class Script(
    val text: String = "",
    val lines: List<Line> = emptyList(),
    val settings: Settings = Settings(),
)

private val speakable = Regex("[a-zA-Z0-9\u3400-\u9fff]")
private val spaces = Regex("[ \t\u3000]+")
private val endings = Regex("""(?:[。！？!?；;…]+|\.+(?=\s|$|[一-鿿]))[”」』’"）】)]*""")
private val stamp = Regex("""(?m)^[ \t]*\d+:\d+:\d+[,.]\d+\s*-->[^\n]*\n""")
private val tags = Regex("""<[^>]*>|\{\\[^\}]*\}""")

fun canSpeak(text: String) = speakable.containsMatchIn(text)

// Match the desktop sentence boundaries and keep surrogate pairs together on forced breaks.
fun splitText(text: String): List<String> = buildList {
    text.lineSequence().forEach { paragraph ->
        val normalized = paragraph.replace(spaces, " ").trim()
        endings.replace(normalized) { it.value + "\n" }.lineSequence().forEach { raw ->
            var sentence = raw.trim()
            while (sentence.length > MAX_READING) {
                val cut = sentence.take(40).indexOfLast { it in "，、：,: " } + 1
                val n = when {
                    cut >= 12 -> cut
                    sentence[35].isHighSurrogate() -> 35
                    else -> 36
                }
                val part = sentence.substring(0, n).trim()
                if (canSpeak(part)) add(part)
                sentence = sentence.substring(n).trim()
            }
            if (canSpeak(sentence)) add(sentence)
        }
    }
}

// Anchor unchanged sentences. A one-for-one edit keeps its speaker but invalidates its reading.
fun revise(old: List<Line>, text: String): List<Line> {
    val next = splitText(text).map { Line(it) }.toMutableList()
    if (old.none { it.hasEdits }) return next
    val positions = old.indices.groupBy { old[it].text }
    var start = 0
    var target = 0
    for (index in 0..next.size) {
        val match = if (index == next.size) old.size else {
            val matches = positions[next[index].text] ?: continue
            val i = matches.binarySearch(start)
            matches.getOrNull(if (i < 0) -i - 1 else i) ?: continue
        }
        if (match - start == index - target) {
            for (offset in 0 until index - target) {
                next[target + offset] = old[start + offset].copy(text = next[target + offset].text, reading = "")
            }
        }
        if (index < next.size) next[index] = old[match]
        start = match + 1
        target = index + 1
    }
    return next
}

fun readScript(bytes: ByteArray, subtitle: Boolean): String {
    val bom = bytes.size >= 2 && ((bytes[0] == (-1).toByte() && bytes[1] == (-2).toByte()) ||
        (bytes[0] == (-2).toByte() && bytes[1] == (-1).toByte()))
    val encodings = if (bom) listOf(Charsets.UTF_16) else listOf(Charsets.UTF_8, charset("GB18030"))
    val decoded = encodings.firstNotNullOfOrNull {
        try {
            it.newDecoder().decode(ByteBuffer.wrap(bytes)).toString()
        } catch (_: CharacterCodingException) {
            null
        }
    } ?: throw IllegalArgumentException("文案编码无法识别，请另存为 UTF-8。")
    val plain = decoded.removePrefix("\uFEFF").replace("\r\n", "\n").replace('\r', '\n').trim()
    val result = if (subtitle || stamp.containsMatchIn(plain)) {
        plain.split(Regex("""\n[ \t]*\n+""")).mapNotNull { block ->
            stamp.find(block)?.let { block.substring(it.range.last + 1).replace(tags, "").trim().replace('\n', ' ') }
        }.joinToString("\n")
    } else plain
    require(result.length <= MAX_TEXT) { "文案超过 $MAX_TEXT 字，请分段导入。" }
    require('\u0000' !in result && canSpeak(result)) { "没有找到可朗读的文案，请选择 TXT 或 SRT 文件。" }
    return result
}
