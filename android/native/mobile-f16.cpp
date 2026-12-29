// The codec uses F16 weights with F32 activations. Widen weights directly
// in registers, preserving ggml's 64-element reduction order and double sum.
#include <cstdint>
#include <cstddef>

extern "C" void __real_ggml_vec_dot_f16_f32(int, float*, size_t, const uint16_t*, size_t,
                                            const float*, size_t, int);

#if defined(__aarch64__)
#include <arm_neon.h>
static constexpr bool supported() { return true; }

static float dot(int n, const uint16_t* x, const float* y) {
    double sum = 0;
    for (int i = 0; i < n; i += 64) {
        float32x4_t partial[4] = {};
        for (int j = 0; j < 64; j += 16) {
            for (int k = 0; k < 4; ++k) {
                const int idx = i + j + 4 * k;
                auto a = vcvt_f32_f16(vreinterpret_f16_u16(vld1_u16(x + idx)));
                partial[k] = vfmaq_f32(partial[k], a, vld1q_f32(y + idx));
            }
        }
        auto even = vaddq_f32(partial[0], partial[2]);
        auto odd = vaddq_f32(partial[1], partial[3]);
        sum += vaddvq_f32(vaddq_f32(even, odd));
    }
    return static_cast<float>(sum);
}
#elif defined(__x86_64__)
#include <cpuid.h>
#include <immintrin.h>
static bool supported() {
    unsigned a, b, c, d;
    return __builtin_cpu_supports("avx") && __get_cpuid(1, &a, &b, &c, &d) && (c & bit_F16C);
}

__attribute__((target("avx,f16c")))
static float dot(int n, const uint16_t* x, const float* y) {
    double sum = 0;
    for (int i = 0; i < n; i += 64) {
        __m256 partial[4] = {};
        for (int j = 0; j < 64; j += 32) {
            for (int k = 0; k < 4; ++k) {
                const int idx = i + j + 8 * k;
                auto a = _mm256_cvtph_ps(_mm_loadu_si128(reinterpret_cast<const __m128i*>(x + idx)));
                partial[k] = _mm256_add_ps(partial[k], _mm256_mul_ps(a, _mm256_loadu_ps(y + idx)));
            }
        }
        auto v = _mm256_add_ps(_mm256_add_ps(partial[0], partial[2]), _mm256_add_ps(partial[1], partial[3]));
        auto p = _mm_add_ps(_mm256_castps256_ps128(v), _mm256_extractf128_ps(v, 1));
        p = _mm_hadd_ps(p, p);
        sum += _mm_cvtss_f32(_mm_hadd_ps(p, p));
    }
    return static_cast<float>(sum);
}
#endif

static bool matchesBackend() {
    uint16_t x[512];
    float y[512];
    for (int i = 0; i < 512; ++i) {
        x[i] = 0x2000 + (i * 107) % 8192;
        y[i] = ((i * 197) % 509 - 254) / 17.0f;
    }
    float reference = 0;
    __real_ggml_vec_dot_f16_f32(512, &reference, 0, x, 0, y, 0, 1);
    return reference == dot(512, x, y);
}

extern "C" void __wrap_ggml_vec_dot_f16_f32(int n, float* result, size_t bs, const uint16_t* x,
                                            size_t bx, const float* y, size_t by, int rows) {
    static const bool fast = supported() && matchesBackend();
    if (fast && rows == 1 && n % 64 == 0) {
        *result = dot(n, x, y);
    } else {
        __real_ggml_vec_dot_f16_f32(n, result, bs, x, bx, y, by, rows);
    }
}
