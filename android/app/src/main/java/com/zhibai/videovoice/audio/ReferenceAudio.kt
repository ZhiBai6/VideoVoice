package com.zhibai.videovoice.audio

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.*
import android.net.Uri
import com.zhibai.videovoice.domain.RATE
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.max

const val RECORD_SECONDS = 30
private const val DURATION_ERROR = "请使用 3 至 30 秒的清晰单人录音。"

fun reference(samples: FloatArray, rate: Int): FloatArray {
    require(rate in 8000..96000 && samples.size in 3 * rate..RECORD_SECONDS * rate) { DURATION_ERROR }
    val mono = if (rate == RATE) samples else Resampler(rate).convert(samples)
    val mean = mono.average().toFloat()
    var peak = 0f
    var voiced = 0
    for (i in mono.indices) {
        mono[i] -= mean
        val amplitude = abs(mono[i])
        if (amplitude > .005f) voiced++
        peak = max(peak, amplitude)
    }
    require(peak.isFinite() && peak > .01f && voiced > RATE / 8) { "没有检测到清晰声音，请检查录音音量。" }
    val gain = (.93f / peak).coerceAtMost(8f)
    for (i in mono.indices) mono[i] = (mono[i] * gain).coerceIn(-1f, 1f)
    return mono
}

/** Decode in memory with the device's codecs. Sources are never copied into the model directory. */
fun readReference(context: Context, uri: Uri, checkActive: () -> Unit): FloatArray {
    require(uri.scheme == "content") { "请使用系统文件选择器。" }
    val extractor = MediaExtractor()
    try {
        context.contentResolver.openAssetFileDescriptor(uri, "r").use { file ->
            checkNotNull(file) { "无法读取录音文件。" }
            require(file.length <= 40L * 1024 * 1024) { "录音文件过大，请选择 40 MiB 以内的音频。" }
            extractor.setDataSource(file)
        }
        val index = (0 until extractor.trackCount).firstOrNull {
            extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("audio/") == true
        } ?: error("文件中没有可读取的音轨。")
        val format = extractor.getTrackFormat(index)
        val mime = format.getString(MediaFormat.KEY_MIME) ?: error("未识别录音格式。")
        if (format.containsKey(MediaFormat.KEY_DURATION)) {
            require(format.getLong(MediaFormat.KEY_DURATION) <= 30_200_000) { DURATION_ERROR }
        }
        extractor.selectTrack(index)
        val pcm = Pcm()
        if (mime == MediaFormat.MIMETYPE_AUDIO_RAW) {
            val block = ByteBuffer.allocateDirect(256 * 1024)
            while (true) {
                checkActive()
                block.clear()
                val length = extractor.readSampleData(block, 0)
                if (length < 0) break
                block.position(0)
                block.limit(length)
                pcm.append(format, block)
                if (!extractor.advance()) break
            }
        } else {
            val codec = MediaCodec.createDecoderByType(mime)
            try {
                codec.configure(format, null, null, 0)
                codec.start()
                val info = MediaCodec.BufferInfo()
                var ending = false
                var idle = 0
                while (true) {
                    checkActive()
                    check(idle++ < 500) { "音频解码超时，请尝试 WAV 录音。" }
                    if (!ending) {
                        val i = codec.dequeueInputBuffer(10_000)
                        if (i >= 0) {
                            val bytes = extractor.readSampleData(checkNotNull(codec.getInputBuffer(i)), 0)
                            if (bytes < 0) {
                                codec.queueInputBuffer(i, 0, 0, 0L, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                                ending = true
                            } else {
                                codec.queueInputBuffer(i, 0, bytes, extractor.sampleTime, 0)
                                extractor.advance()
                            }
                        }
                    }
                    val i = codec.dequeueOutputBuffer(info, 10_000)
                    if (i >= 0) {
                        idle = 0
                        if (info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0) {
                            val buffer = checkNotNull(codec.getOutputBuffer(i))
                            buffer.position(info.offset)
                            buffer.limit(info.offset + info.size)
                            pcm.append(codec.outputFormat, buffer)
                        }
                        codec.releaseOutputBuffer(i, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
                    }
                }
            } finally {
                codec.release()
            }
        }
        return pcm.finish()
    } finally {
        extractor.release()
    }
}

private class Pcm {
    private var rate = 0
    private var samples = FloatArray(0)
    private var n = 0

    fun append(format: MediaFormat, buffer: ByteBuffer) {
        val hz = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
        val channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
        val encoding = if (format.containsKey(MediaFormat.KEY_PCM_ENCODING)) format.getInteger(MediaFormat.KEY_PCM_ENCODING)
            else AudioFormat.ENCODING_PCM_16BIT
        require(hz in 8000..96000 && channels in 1..2 && (rate == 0 || hz == rate)) {
            "请选择单声道或双声道录音。"
        }
        if (rate == 0) {
            rate = hz
            samples = FloatArray(rate * RECORD_SECONDS + rate / 5)
        }
        val stride = when (encoding) {
            AudioFormat.ENCODING_PCM_16BIT -> 2
            AudioFormat.ENCODING_PCM_FLOAT -> 4
            else -> error("暂不支持这种采样格式，请导入 16 位 WAV。")
        }
        buffer.order(ByteOrder.LITTLE_ENDIAN)
        while (buffer.remaining() >= stride * channels) {
            require(n < samples.size) { DURATION_ERROR }
            var sum = 0f
            repeat(channels) {
                sum += if (stride == 4) buffer.float else buffer.short.toFloat() / 32768f
            }
            samples[n++] = sum / channels
        }
    }

    fun finish() = reference(samples.copyOf(minOf(n, rate * RECORD_SECONDS)), rate)
}

/** Foreground, explicitly started recording only. No temporary audio file or recording service. */
fun recordReference(
    context: Context, stop: () -> Boolean, checkActive: () -> Unit, progress: (Int) -> Unit,
): FloatArray {
    check(context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
        "录音需要麦克风权限，也可以直接导入音频。"
    }
    val rate = 48000
    val channel = AudioFormat.CHANNEL_IN_MONO
    val encoding = AudioFormat.ENCODING_PCM_16BIT
    val bytes = AudioRecord.getMinBufferSize(rate, channel, encoding)
    check(bytes > 0) { "这台设备暂不支持录音，请从文件导入。" }
    val recorder = AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.MIC)
        .setAudioFormat(AudioFormat.Builder().setEncoding(encoding).setSampleRate(rate).setChannelMask(channel).build())
        .setBufferSizeInBytes(max(bytes * 2, rate / 2)).build()
    try {
        recorder.startRecording()
        check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "麦克风不可用，请检查权限。" }
        val block = ShortArray(rate / 10)
        val samples = FloatArray(rate * RECORD_SECONDS)
        var n = 0
        while (n < samples.size && !stop()) {
            checkActive()
            val count = recorder.read(block, 0, minOf(block.size, samples.size - n))
            check(count > 0) { "录音中断，请重新录制。" }
            for (i in 0 until count) samples[n++] = block[i] / 32768f
            progress(n * 1000 / rate)
        }
        checkActive()
        return reference(samples.copyOf(n), rate)
    } finally {
        if (recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING) recorder.stop()
        recorder.release()
    }
}
