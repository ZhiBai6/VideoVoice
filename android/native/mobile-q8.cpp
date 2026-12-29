// Accelerate Q8_0 matmuls without raising the minimum instruction set of the APK.
// The ggml type trait and its portable implementation live in separate objects.
#define GGML_COMMON_DECL_CPP
#include "ggml-common.h"
#include <cstddef>
#include <cstring>

extern "C" void __real_ggml_vec_dot_q8_0_q8_0(int, float*, size_t, const void*, size_t,
                                               const void*, size_t, int);

#if defined(__aarch64__)
#include <arm_neon.h>
#include <asm/hwcap.h>
#include <sys/auxv.h>

static bool supported() { return (getauxval(AT_HWCAP) & HWCAP_ASIMDDP) != 0; }

static inline float scale(ggml_half bits) {
    __fp16 value;
    std::memcpy(&value, &bits, sizeof(value));
    return value;
}

__attribute__((target("dotprod")))
static float dot(int blocks, const block_q8_0* x, const block_q8_0* y) {
    float32x4_t sums[2] = {vdupq_n_f32(0), vdupq_n_f32(0)};
    for (int i = 0; i < blocks; i += 2) {
        for (int lane = 0; lane < 2; ++lane) {
            const auto& a = x[i + lane];
            const auto& b = y[i + lane];
            // Keep the portable NEON kernel's pair grouping and reduction order.
            const auto a0 = vreinterpretq_s16_s8(vld1q_s8(a.qs));
            const auto a1 = vreinterpretq_s16_s8(vld1q_s8(a.qs + 16));
            const auto b0 = vreinterpretq_s16_s8(vld1q_s8(b.qs));
            const auto b1 = vreinterpretq_s16_s8(vld1q_s8(b.qs + 16));
            auto product = vdotq_s32(vdupq_n_s32(0), vreinterpretq_s8_s16(vzip1q_s16(a0, a1)),
                                     vreinterpretq_s8_s16(vzip1q_s16(b0, b1)));
            product = vdotq_s32(product, vreinterpretq_s8_s16(vzip2q_s16(a0, a1)),
                                vreinterpretq_s8_s16(vzip2q_s16(b0, b1)));
            sums[lane] = vmlaq_n_f32(sums[lane], vcvtq_f32_s32(product), scale(a.d) * scale(b.d));
        }
    }
    return vaddvq_f32(sums[0]) + vaddvq_f32(sums[1]);
}
#elif defined(__x86_64__)
#include <immintrin.h>
extern "C" float ggml_table_f32_f16[1 << 16];
static bool supported() { return __builtin_cpu_supports("avx2"); }

__attribute__((target("avx2")))
static float dot(int blocks, const block_q8_0* x, const block_q8_0* y) {
    float sum = 0;
    for (int i = 0; i < blocks; ++i) {
        // Signed widening avoids saturation, including pairs of -128.
        __m256i product = _mm256_setzero_si256();
        for (int j = 0; j < QK8_0; j += 16) {
            auto a = _mm_loadu_si128(reinterpret_cast<const __m128i*>(x[i].qs + j));
            auto b = _mm_loadu_si128(reinterpret_cast<const __m128i*>(y[i].qs + j));
            product = _mm256_add_epi32(product,
                _mm256_madd_epi16(_mm256_cvtepi8_epi16(a), _mm256_cvtepi8_epi16(b)));
        }
        auto p = _mm_add_epi32(_mm256_castsi256_si128(product), _mm256_extracti128_si256(product, 1));
        p = _mm_add_epi32(p, _mm_srli_si128(p, 8));
        p = _mm_add_epi32(p, _mm_srli_si128(p, 4));
        sum += _mm_cvtsi128_si32(p) * (ggml_table_f32_f16[x[i].d] * ggml_table_f32_f16[y[i].d]);
    }
    return sum;
}
#endif

// Check the linked backend once per process, including extreme signed values
// and non-uniform scales. Keep its portable path if reductions ever diverge.
static bool matchesBackend() {
    block_q8_0 x[16], y[16];
    for (int i = 0; i < 16; ++i) {
        x[i].d = 0x2187 + i * 211;
        y[i].d = 0x3129 - i * 103;
        for (int j = 0; j < QK8_0; ++j) {
            x[i].qs[j] = (41 * i + 19 * j) % 256 - 128;
            y[i].qs[j] = (79 * i + 13 * j) % 256 - 128;
        }
    }
    float reference = 0;
    __real_ggml_vec_dot_q8_0_q8_0(16 * QK8_0, &reference, 0, x, 0, y, 0, 1);
    return reference == dot(16, x, y);
}

extern "C" void __wrap_ggml_vec_dot_q8_0_q8_0(int n, float* result, size_t bs, const void* x,
                                               size_t bx, const void* y, size_t by, int rows) {
    static const bool fast = supported() && matchesBackend();
    if (fast && rows == 1 && n % (2 * QK8_0) == 0) {
        *result = dot(n / QK8_0, static_cast<const block_q8_0*>(x), static_cast<const block_q8_0*>(y));
    } else {
        __real_ggml_vec_dot_q8_0_q8_0(n, result, bs, x, bx, y, by, rows);
    }
}
