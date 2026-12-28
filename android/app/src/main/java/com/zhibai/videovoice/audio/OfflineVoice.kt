package com.zhibai.videovoice.audio

import com.k2fsa.sherpa.onnx.*
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.Profiles
import com.zhibai.videovoice.models.VoiceFiles
import java.io.Closeable
import java.io.File
import kotlin.math.abs

/** Only verified private directories reach JNI. There is never more than one loaded engine. */
class OfflineVoice(private val profiles: Profiles? = null) : Speech, Closeable {
    private var tts: OfflineTts? = null
    @Volatile private var handle = 0L
    private var mode: Model? = null
    private var active: VoiceFiles? = null
    private var singleVoice = false
    private var converter: Resampler? = null

    @Synchronized
    fun prepare(model: Model, files: VoiceFiles) {
        if (active == files && mode == model && (tts != null || handle != 0L)) return
        close()
        val dir = checkNotNull(files.model.parentFile)
        fun path(file: String) = File(dir, file).absolutePath
        mode = model
        if (model.isQwen) {
            val codec = checkNotNull(files.codec)
            check(files.model.isFile && codec.isFile) { "模型文件缺失，请重新安装。" }
            handle = QwenNative.open(files.model.absolutePath.toByteArray(), codec.absolutePath.toByteArray())
            check(handle != 0L) { "千问加载失败，请检查模型文件和可用内存。" }
            active = files
            return
        }
        check(model.required.all { File(dir, it).length() > 0 }) { "请先在模型管理中安装完整的语音模型。" }
        singleVoice = model == Model.MELO
        val threads = (Runtime.getRuntime().availableProcessors() / 2).coerceIn(1, 4)
        val config = if (singleVoice) {
            OfflineTtsModelConfig(
                vits = OfflineTtsVitsModelConfig(
                    model = path(model.filename), tokens = path("tokens.txt"), lexicon = path("lexicon.txt")
                ), numThreads = threads
            )
        } else {
            OfflineTtsModelConfig(
                kokoro = OfflineTtsKokoroModelConfig(
                    model = path(model.filename), tokens = path("tokens.txt"), voices = path("voices.bin"),
                    lexicon = listOf("lexicon-us-en.txt", "lexicon-zh.txt").joinToString(",", transform = ::path),
                    dataDir = path("espeak-ng-data"),
                ), numThreads = threads
            )
        }
        val suffix = if (singleVoice) ".fst" else "-zh.fst"
        val rules = listOf("date", "phone", "number").joinToString(",") { path(it + suffix) }
        val loaded = OfflineTts(null, OfflineTtsConfig(model = config, ruleFsts = rules))
        try {
            val rate = loaded.sampleRate()
            check(if (singleVoice) rate in 16000..48000 && loaded.numSpeakers() >= 1
                else rate == RATE && loaded.numSpeakers() > SPEAKERS.last) { "该模型的采样率或音色不兼容。" }
            converter = if (rate == RATE) null else Resampler(rate)
            active = files
            tts = loaded
        } catch (e: Throwable) {
            loaded.release()
            throw e
        }
    }

    fun probe(model: Model, files: VoiceFiles) {
        try {
            prepare(model, files)
            // Base needs a user-authorized reference. Loading validates its native runtime and files.
            if (model.isClone) return
            val samples = if (model.isQwen) synthesize("你好。", 110, 1f)
                else synthesize("你好，欢迎使用离线配音。", SPEAKERS.first, 1f)
            check(samples.size in RATE / 4..RATE * 30 && samples.all { it.isFinite() } &&
                samples.any { abs(it) > .003f }) { "模型试读失败，无法使用该版本。" }
        } finally {
            close()
        }
    }

    @Synchronized
    override fun synthesize(text: String, speaker: Int, speed: Float): FloatArray {
        if (handle != 0L) {
            val model = checkNotNull(mode)
            val ref = if (model.isClone) checkNotNull(profiles).load(speaker) else null
            require(ref == null || ref.profile.model == model) { "请选择为${model.group.title}创建的音色。" }
            require(ref != null || speaker in QWEN_SPEAKERS)
            val samples = QwenNative.speak(handle, text.toByteArray(), speaker - 110,
                (text.length * 9 + 50).coerceIn(110, 980), ref?.features, ref?.text?.toByteArray(), model.voiceDim)
                ?: error("千问未生成有效语音，请检查音色、缩短文案后重试。")
            return adjustTempo(samples, speed)
        }
        val engine = checkNotNull(tts) { "请先选择模型。" }
        val audio = engine.generate(text, if (singleVoice) 0 else speaker, speed)
        check(audio.sampleRate == engine.sampleRate()) { "离线引擎返回的采样率不正确。" }
        return converter?.convert(audio.samples) ?: audio.samples
    }

    @Synchronized
    fun extract(samples: FloatArray, transcribed: Boolean): ByteArray {
        val model = checkNotNull(mode)
        check(model.isClone && handle != 0L) { "请先安装千问音色克隆模型。" }
        return QwenNative.extract(handle, samples, transcribed, model.voiceDim)
            ?: error("无法提取音色，请使用清晰、单人说话的录音。")
    }

    fun cancel() {
        if (handle != 0L) QwenNative.cancel()
    }

    @Synchronized
    override fun close() {
        if (handle != 0L) QwenNative.release(handle)
        handle = 0
        mode = null
        tts?.release()
        tts = null
        active = null
        converter = null
    }
}
