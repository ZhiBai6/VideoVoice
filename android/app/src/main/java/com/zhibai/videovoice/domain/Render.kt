package com.zhibai.videovoice.domain

import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

const val RATE = 24000

fun interface Speech {
    fun synthesize(text: String, speaker: Int, speed: Float): FloatArray
}

data class AudioInfo(val durationMs: Int, val peaks: List<Int>)

private fun wavHeader(frames: Int) = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
    put("RIFF".toByteArray())
    putInt(36 + frames * 2)
    put("WAVEfmt ".toByteArray())
    putInt(16)
    putShort(1)
    putShort(1)
    putInt(RATE)
    putInt(RATE * 2)
    putShort(2)
    putShort(16)
    put("data".toByteArray())
    putInt(frames * 2)
}.array()

private fun millis(frames: Int) = (frames * 1000.0 / RATE).roundToInt()

private fun stamp(frames: Int): String {
    val time = millis(frames)
    return String.format(Locale.ROOT, "%02d:%02d:%02d,%03d",
        time / 3600000, time / 60000 % 60, time / 1000 % 60, time % 1000)
}

private fun pcm(samples: FloatArray, volume: Int, sentence: Int): ByteArray {
    val first = samples.indexOfFirst { abs(it) > .003f }
    require(first >= 0 && samples.all { it.isFinite() }) {
        "第 $sentence 句没有生成有效声音，请检查文字或换一个音色。"
    }
    val from = (first - RATE * 35 / 1000).coerceAtLeast(0)
    val to = (samples.indexOfLast { abs(it) > .003f } + RATE * 75 / 1000).coerceAtMost(samples.size)
    val fade = minOf((to - from) / 2, 96)
    val bytes = ByteBuffer.allocate((to - from) * 2).order(ByteOrder.LITTLE_ENDIAN)
    for (i in from until to) {
        val edge = minOf(i - from, to - 1 - i)
        val gain = if (edge < fade) edge.toFloat() / fade else 1f
        val scaled = (samples[i] * gain * volume / 100f).coerceIn(-1f, 1f)
        bytes.putShort((scaled * 32767).roundToInt().toShort())
    }
    return bytes.array()
}

// Only one sentence is in memory at a time. Gaps are outside both adjacent subtitle intervals.
fun render(
    directory: File,
    lines: List<Line>,
    settings: Settings,
    engine: Speech,
    checkActive: () -> Unit = {},
    progress: (Int, Int) -> Unit = { _, _ -> },
): AudioInfo {
    require(lines.isNotEmpty()) { "请先输入可以朗读的文案。" }
    var frames = 0
    val silence = ByteArray(settings.gap * RATE / 1000 * 2)
    val peaks = ArrayList<Int>()
    fun write(out: RandomAccessFile, bytes: ByteArray) {
        require(frames + bytes.size / 2 < 1_000_000_000) { "配音过长，请分段生成。" }
        out.write(bytes)
        val samples = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        while (samples.hasRemaining()) {
            val block = frames++ / (RATE / 20)
            if (block == peaks.size) peaks.add(0)
            val amplitude = abs(samples.get().toInt()) / 128
            if (amplitude > peaks[block]) peaks[block] = amplitude
        }
    }

    RandomAccessFile(File(directory, "voice.wav"), "rw").use { wav ->
        wav.setLength(0)
        wav.seek(44)
        File(directory, "voice.srt").bufferedWriter().use { srt ->
            srt.write("\uFEFF")
            lines.forEachIndexed { index, line ->
                checkActive()
                progress(index, lines.size)
                val id = line.assigned(settings.model) ?: settings.selected ?: error("请选择个人音色。")
                val valid = when (settings.model) {
                    Model.MELO -> id == 103
                    Model.QWEN, Model.QWEN17 -> id in QWEN_SPEAKERS
                    Model.CLONE, Model.CLONE17 -> id >= 1000
                    else -> id in SPEAKERS
                }
                require(valid && canSpeak(line.speech) && line.speech.length <= MAX_READING) {
                    "请检查第 ${index + 1} 句的文字、音色和读音。"
                }
                val generated = engine.synthesize(line.speech, id, settings.speed / 100f)
                checkActive()
                val audio = pcm(generated, settings.volume, index + 1)
                if (index != 0) write(wav, silence)
                val start = stamp(frames)
                write(wav, audio)
                srt.write("${index + 1}\n$start --> ${stamp(frames)}\n${line.text}\n\n")
            }
        }
        checkActive()
        wav.seek(0)
        wav.write(wavHeader(frames))
    }
    val bars = List(120) { i ->
        val start = i * peaks.size / 120
        val end = maxOf(start + 1, (i + 1) * peaks.size / 120)
        peaks.subList(start, end).max()
    }
    return AudioInfo(millis(frames), bars)
}
