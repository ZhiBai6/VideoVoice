package com.zhibai.videovoice.audio

import com.zhibai.videovoice.domain.RATE
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/** Windowed sinc with a cached polyphase filter, to keep all exports on the same 24 kHz clock. */
class Resampler(private val source: Int) {
    private val half = 24
    private val phases = 512
    private val cutoff = minOf(1.0, RATE.toDouble() / source) * .93
    private val filters = Array(phases) { phase ->
        val weights = FloatArray(half * 2) { tap ->
            val x = PI * (tap - half + 1 - phase.toDouble() / phases)
            val sinc = if (x == 0.0) cutoff else sin(cutoff * x) / x
            (sinc * (.42 + .5 * cos(x / half) + .08 * cos(2 * x / half))).toFloat()
        }
        val sum = weights.sum()
        for (i in weights.indices) weights[i] /= sum
        weights
    }

    fun convert(input: FloatArray) = FloatArray((input.size.toDouble() * RATE / source).roundToInt()) { i ->
        val position = i.toLong() * source
        val first = (position / RATE).toInt() - half + 1
        val coeffs = filters[(position % RATE * phases / RATE).toInt()]
        var result = 0f
        for (j in coeffs.indices) {
            val index = first + j
            if (index in input.indices) result += input[index] * coeffs[j]
        }
        result
    }
}
