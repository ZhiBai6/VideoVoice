package com.zhibai.videovoice.audio

import com.zhibai.videovoice.domain.RATE
import de.sciss.jump3r.mp3.*
import de.sciss.jump3r.mpg.MPGLib
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

// Use the codec directly. The library's desktop wrapper requires javax.sound.sampled.
private fun encoder(): Lame {
    val lame = Lame()
    val gain = GainAnalysis()
    val bits = BitStream()
    val version = Version()
    val tags = ID3Tag()
    val presets = Presets()
    val quantize = Quantize()
    val quantizePvt = QuantizePVT()
    val vbr = VBRTag()
    val reservoir = Reservoir()
    val tables = Takehiro()
    val mpg = MPGLib()
    lame.setModules(gain, bits, presets, quantizePvt, quantize, vbr, version, tags, mpg)
    bits.setModules(gain, mpg, version, vbr)
    tags.setModules(bits, version)
    presets.setModules(lame)
    quantize.setModules(bits, reservoir, quantizePvt, tables)
    quantizePvt.setModules(tables, reservoir, PsyModel())
    vbr.setModules(lame, bits, version)
    reservoir.setModules(bits)
    tables.setModules(quantizePvt)
    return lame
}

/** Input is exclusively VideoVoice's fixed mono PCM WAV, never external files. */
fun encodeMp3(wav: File, destination: File, checkActive: () -> Unit = {}) {
    val codec = encoder()
    val params = codec.lame_init().apply {
        in_samplerate = RATE
        out_samplerate = RATE
        num_channels = 1
        mode = MPEGMode.MONO
        brate = 128
        quality = 4
        VBR = VbrMode.vbr_off
        bWriteVbrTag = false
        write_id3tag_automatic = false
    }
    try {
        check(codec.lame_init_params(params) == 0) { "无法启动 MP3 编码器。" }
        RandomAccessFile(wav, "r").use { input ->
            input.seek(44)
            val pcm = ByteBuffer.allocate(8192).order(ByteOrder.LITTLE_ENDIAN)
            val samples = IntArray(pcm.capacity() / 2)
            val mp3 = ByteArray(16384)
            destination.outputStream().buffered().use { output ->
                fun write(count: Int) {
                    check(count >= 0) { "MP3 编码失败。" }
                    output.write(mp3, 0, count)
                }
                while (input.filePointer < input.length()) {
                    checkActive()
                    val size = minOf(pcm.capacity().toLong(), input.length() - input.filePointer).toInt()
                    input.readFully(pcm.array(), 0, size)
                    for (i in 0 until size / 2) samples[i] = pcm.getShort(i * 2).toInt() shl 16
                    write(codec.lame_encode_buffer_int(params, samples, samples, size / 2, mp3, 0, mp3.size))
                }
                write(codec.lame_encode_flush(params, mp3, 0, mp3.size))
            }
        }
    } finally {
        codec.lame_close(params)
    }
}
