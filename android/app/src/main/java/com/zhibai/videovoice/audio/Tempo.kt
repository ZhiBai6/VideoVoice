package com.zhibai.videovoice.audio

import com.zhibai.videovoice.domain.RATE
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Time-scale decoded Qwen audio by matching adjacent 20 ms waveforms before crossfading. */
fun adjustTempo(input: FloatArray, speed: Float): FloatArray {
    require(speed in .65f..1.55f)
    if (speed == 1f || input.size < RATE / 10) return input
    val hop = RATE / 50
    val radius = RATE / 100
    val output = FloatArray((input.size / speed).roundToInt())
    input.copyInto(output, endIndex = 2 * hop)
    var at = hop
    while (at < output.size) {
        val expected = (at * speed).roundToInt()
        val count = minOf(2 * hop, output.size - at)
        val limit = input.size - count
        var best = expected.coerceIn(0, limit)
        if (count >= hop) {
            var score = -Double.MAX_VALUE
            val low = (expected - radius).coerceIn(0, limit)
            val high = minOf(limit, expected + radius)
            for (candidate in low..high step 2) {
                var dot = 0.0
                var norm = 1e-9
                for (i in 0 until hop step 3) {
                    val x = input[candidate + i]
                    dot += x * output[at + i]
                    norm += x * x
                }
                val similarity = dot / sqrt(norm)
                if (similarity > score) {
                    score = similarity
                    best = candidate
                }
            }
        }
        for (i in 0 until count) {
            val weight = (i.toFloat() / hop).coerceAtMost(1f)
            output[at + i] += (input[best + i] - output[at + i]) * weight
        }
        at += hop
    }
    return output
}
