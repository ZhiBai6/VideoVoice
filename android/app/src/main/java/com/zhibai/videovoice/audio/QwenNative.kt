package com.zhibai.videovoice.audio

internal object QwenNative {
    init { System.loadLibrary("videovoice_qwen") }

    external fun open(model: ByteArray, codec: ByteArray): Long
    external fun release(handle: Long)
    external fun cancel()
    external fun extract(handle: Long, samples: FloatArray, transcribed: Boolean, dimension: Int): ByteArray?
    external fun speak(handle: Long, prompt: ByteArray, speaker: Int, limit: Int,
                       features: ByteArray?, transcript: ByteArray?, dimension: Int, seed: Long = -1L): FloatArray?
}
