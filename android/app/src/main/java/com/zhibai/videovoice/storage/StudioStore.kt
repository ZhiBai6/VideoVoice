package com.zhibai.videovoice.storage

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import android.util.AtomicFile
import com.zhibai.videovoice.audio.encodeMp3
import com.zhibai.videovoice.domain.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID

enum class Format(val ext: String, val mime: String, val label: String) {
    WAV("wav", "audio/wav", "WAV 无损音频"),
    MP3("mp3", "audio/mpeg", "MP3 音频"),
    SRT("srt", "application/x-subrip", "SRT 字幕")
}

data class Take(val dir: File, val script: Script, val created: Long, val info: AudioInfo) {
    val id get() = dir.name
    val title get() = script.lines.first().text
    fun file(format: Format) = File(dir, "voice.${format.ext}")
    fun fileName(format: Format): String {
        val date = Instant.ofEpochMilli(created).atZone(ZoneId.systemDefault())
        return "VideoVoice-${date.format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss", Locale.ROOT))}.${format.ext}"
    }
}

private fun Script.toJson() = JSONObject().apply {
    put("text", text)
    put("model", settings.model?.key.orEmpty())
    put("qwen", settings.qwen)
    put("personal", settings.personal)
    put("personal17", settings.personal17)
    put("speaker", settings.speaker)
    put("speed", settings.speed)
    put("volume", settings.volume)
    put("gap", settings.gap)
    val edits = JSONArray()
    lines.forEachIndexed { i, line ->
        if (line.hasEdits) {
            edits.put(JSONObject().put("i", i).put("text", line.text)
                .put("qwen", line.qwen).put("personal", line.personal).put("personal17", line.personal17)
                .put("speaker", line.speaker).put("reading", line.reading))
        }
    }
    put("edits", edits)
}

private fun JSONObject.toScript(): Script {
    val text = getString("text")
    val lines = splitText(text).map { Line(it) }.toMutableList()
    val edits = getJSONArray("edits")
    for (index in 0 until edits.length()) {
        val edit = edits.getJSONObject(index)
        val i = edit.getInt("i")
        if (lines.getOrNull(i)?.text == edit.getString("text")) {
            lines[i] = lines[i].copy(speaker = edit.optInt("speaker").takeIf { it in SPEAKERS },
                qwen = edit.optInt("qwen").takeIf { it in QWEN_SPEAKERS },
                personal = edit.optInt("personal").takeIf { it >= 1000 },
                personal17 = edit.optInt("personal17").takeIf { it >= 1000 },
                reading = edit.getString("reading"))
        }
    }
    // 1.0 drafts and takes used the quantized Kokoro engine exclusively.
    val model = if (has("model")) Model.byKey(getString("model")) else Model.SMALL
    return Script(text, lines, Settings(getInt("speaker"), getInt("speed"), getInt("volume"), getInt("gap"), model,
        optInt("qwen", 110), optInt("personal").takeIf { it >= 1000 }, optInt("personal17").takeIf { it >= 1000 }))
}

class StudioStore(private val context: Context) {
    private val takes = File(context.filesDir, "takes")
    private val draft = AtomicFile(File(context.filesDir, "draft.json"))
    private val preview = File(context.cacheDir, "preview")

    fun load(): Pair<Script, List<Take>> {
        takes.mkdirs()
        val script = runCatching { JSONObject(String(draft.readFully(), Charsets.UTF_8)).toScript() }
            .getOrDefault(Script())
        val history = takes.listFiles().orEmpty().mapNotNull { dir ->
            if (dir.name.startsWith(".pending-")) {
                dir.deleteRecursively()
                return@mapNotNull null
            }
            runCatching {
                val metadata = JSONObject(File(dir, "project.json").readText())
                val peaks = metadata.getJSONArray("peaks")
                val take = Take(dir, metadata.toScript(), metadata.getLong("created"),
                    AudioInfo(metadata.getInt("duration"), List(peaks.length()) { peaks.getInt(it) }))
                take.takeIf { it.script.lines.isNotEmpty() && it.file(Format.WAV).length() > 44 &&
                    it.file(Format.SRT).isFile }
            }.getOrNull()
        }.sortedByDescending { it.created }
        return script to history
    }

    @Synchronized
    fun save(script: Script) {
        val stream = draft.startWrite()
        try {
            stream.write(script.toJson().toString().toByteArray())
            draft.finishWrite(stream)
        } catch (e: Exception) {
            draft.failWrite(stream)
            throw e
        }
    }

    fun generate(
        script: Script,
        engine: Speech,
        previewOnly: Boolean,
        checkActive: () -> Unit,
        progress: (Int, Int) -> Unit,
    ): Take {
        val id = UUID.randomUUID().toString()
        val staging = if (previewOnly) preview else File(takes, ".pending-$id")
        staging.mkdirs()
        try {
            val info = render(staging, script.lines, script.settings, engine, checkActive, progress)
            val created = System.currentTimeMillis()
            if (previewOnly) return Take(staging, script, created, info)
            val metadata = script.toJson().put("created", created)
                .put("duration", info.durationMs).put("peaks", JSONArray(info.peaks))
            File(staging, "project.json").writeText(metadata.toString())
            checkActive()
            val destination = File(takes, id)
            check(staging.renameTo(destination)) { "保存作品失败，请检查可用空间。" }
            return Take(destination, script, created, info)
        } catch (e: Throwable) {
            staging.deleteRecursively()
            throw e
        }
    }

    fun remove(take: Take) {
        require(take.dir.parentFile == takes)
        check(take.dir.deleteRecursively()) { "无法删除这条配音。" }
    }

    fun prepareFile(take: Take, format: Format, checkActive: () -> Unit): File {
        val file = take.file(format)
        if (format == Format.MP3 && !file.isFile) {
            val pending = File(take.dir, "voice.mp3.part")
            try {
                encodeMp3(take.file(Format.WAV), pending, checkActive)
                checkActive()
                check(pending.renameTo(file)) { "保存 MP3 失败。" }
            } finally {
                pending.delete()
            }
        }
        check(file.isFile && file.length() > 0) { "作品文件已丢失，请重新生成。" }
        return file
    }

    fun writeDocument(file: File, uri: Uri) {
        val out = context.contentResolver.openOutputStream(uri, "wt") ?: error("无法写入所选位置。")
        out.use { target -> file.inputStream().use { it.copyTo(target) } }
    }

    fun readDocument(uri: Uri): String {
        val resolver = context.contentResolver
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { if (it.moveToFirst()) it.getString(0) else null }.orEmpty()
        val bytes = ByteArrayOutputStream()
        val stream = resolver.openInputStream(uri) ?: error("无法读取所选文件。")
        stream.use {
            val buffer = ByteArray(8192)
            while (true) {
                val count = it.read(buffer)
                if (count < 0) break
                require(bytes.size() + count <= 1024 * 1024) { "文件过大，请选择 1 MB 以内的文案。" }
                bytes.write(buffer, 0, count)
            }
        }
        return readScript(bytes.toByteArray(), name.endsWith(".srt", true))
    }
}
