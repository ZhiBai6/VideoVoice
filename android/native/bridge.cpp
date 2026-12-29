// The Kotlin worker owns one context. Only the cancellation counter is accessed from the UI thread.
#include <jni.h>
#include <atomic>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>
#include "qwen.h"

namespace {
constexpr int rate = 24000;
bool validDimension(int dim) { return dim == 1024 || dim == 2048; }
constexpr int books = 16;
constexpr int framesMax = 375;
const char* speakers[] = {
    "vivian", "serena", "ono_anna", "sohee", "uncle_fu", "dylan", "eric", "ryan", "aiden"
};
std::atomic<uint64_t> cancellation{0};
bool stopped(void* token) {
    return cancellation.load() != *static_cast<uint64_t*>(token);
}

// GetStringUTFChars would yield modified UTF-8 for supplementary Unicode characters.
std::string utf8(JNIEnv* env, jbyteArray bytes) {
    if (!bytes) return {};
    const auto size = env->GetArrayLength(bytes);
    if (size < 1 || size > 4096) return {};
    std::string value(size, '\0');
    env->GetByteArrayRegion(bytes, 0, size, reinterpret_cast<jbyte*>(value.data()));
    return value.find('\0') == std::string::npos ? value : std::string{};
}

struct Reference {
    qt_voice_ref value{};
    ~Reference() { qt_voice_ref_free(&value); }
};
struct Audio {
    qt_audio value{};
    ~Audio() { qt_audio_free(&value); }
};
}  // namespace

#define VV(name) Java_com_zhibai_videovoice_audio_QwenNative_##name

extern "C" JNIEXPORT jlong JNICALL VV(open)(JNIEnv* env, jobject, jbyteArray model, jbyteArray codec) {
    try {
        const auto modelPath = utf8(env, model), codecPath = utf8(env, codec);
        if (modelPath.empty() || codecPath.empty()) return 0;
        // Never log a prompt, transcript or personal data.
        qt_log_set([](qt_log_level, const char*, void*) {}, nullptr);
        qt_init_params params{};
        qt_init_default_params(&params);
        params.talker_path = modelPath.c_str();
        params.codec_path = codecPath.c_str();
        params.device = "CPU";
        params.codec_chunk_sec = 4.0f;
        return reinterpret_cast<jlong>(qt_init(&params));
    } catch (...) { return 0; }
}

extern "C" JNIEXPORT void JNICALL VV(release)(JNIEnv*, jobject, jlong handle) {
    qt_free(reinterpret_cast<qt_context*>(handle));
}

extern "C" JNIEXPORT void JNICALL VV(cancel)(JNIEnv*, jobject) { ++cancellation; }

// 0.6B uses 1024 floats and 1.7B uses 2048. The optional 16 x T codes make
// the payload lengths overlap, so always use the selected model's dimension.
// These data stay in app-private storage. Neither the source file nor a waveform is kept.
extern "C" JNIEXPORT jbyteArray JNICALL VV(extract)(JNIEnv* env, jobject, jlong handle,
                                                    jfloatArray samples, jboolean transcribed, jint dim) {
    try {
        const int n = env->GetArrayLength(samples);
        if (!handle || !validDimension(dim) || n < rate * 3 || n > rate * 30) return nullptr;
        std::vector<float> pcm(n);
        env->GetFloatArrayRegion(samples, 0, n, pcm.data());
        for (float f : pcm) if (!std::isfinite(f) || std::abs(f) > 1.1f) return nullptr;
        Reference reference;
        auto& ref = reference.value;
        if (qt_extract_voice_ref(reinterpret_cast<qt_context*>(handle), pcm.data(), n, &ref, transcribed) != QT_STATUS_OK ||
            !ref.ref_spk_emb || ref.ref_spk_dim != dim) return nullptr;
        if (transcribed && (ref.ref_T < 1 || ref.ref_T > framesMax || ref.num_codebooks != books || !ref.ref_codes))
            return nullptr;
        const int codeBytes = transcribed ? ref.ref_T * books * 4 : 0;
        auto out = env->NewByteArray(dim * 4 + codeBytes);
        if (!out) return nullptr;
        env->SetByteArrayRegion(out, 0, dim * 4, reinterpret_cast<jbyte*>(ref.ref_spk_emb));
        if (codeBytes) env->SetByteArrayRegion(out, dim * 4, codeBytes, reinterpret_cast<jbyte*>(ref.ref_codes));
        return out;
    } catch (...) { return nullptr; }
}

extern "C" JNIEXPORT jfloatArray JNICALL VV(speak)(JNIEnv* env, jobject, jlong handle,
        jbyteArray prompt, jint speaker, jint limit, jbyteArray features, jbyteArray transcript, jint dim, jlong seed) {
    try {
        uint64_t token = cancellation.load();
        const auto text = utf8(env, prompt);
        if (!handle || text.empty() || limit < 16 || limit > 1024) return nullptr;
        qt_tts_params job{};
        qt_tts_default_params(&job);
        job.text = text.c_str();
        job.lang = "Chinese";
        if (seed >= 0) job.seed = seed;
        job.max_new_tokens = limit;
        job.cancel = stopped;
        job.cancel_user_data = &token;
        std::vector<float> embedding;
        std::vector<int32_t> codes;
        const auto words = utf8(env, transcript);
        if (features) {
            if (!validDimension(dim)) return nullptr;
            const int tail = env->GetArrayLength(features) - 4 * dim;
            if (tail < 0 || tail > framesMax * books * 4 || tail % (books * 4) || (tail == 0) != words.empty())
                return nullptr;
            embedding.resize(dim);
            env->GetByteArrayRegion(features, 0, dim * 4, reinterpret_cast<jbyte*>(embedding.data()));
            for (float v : embedding) if (!std::isfinite(v) || std::abs(v) > 1000) return nullptr;
            job.ref_spk_emb = embedding.data();
            job.ref_spk_dim = dim;
            if (tail) {
                codes.resize(tail / 4);
                env->GetByteArrayRegion(features, dim * 4, tail, reinterpret_cast<jbyte*>(codes.data()));
                for (auto id : codes) if (id < 0 || id >= 2048) return nullptr;
                job.ref_codes = codes.data();
                job.ref_T = tail / (books * 4);
                job.ref_text = words.c_str();
            }
        } else {
            if (dim != 0 || speaker < 0 || speaker >= 9) return nullptr;
            job.speaker = speakers[speaker];
        }
        Audio output;
        auto& audio = output.value;
        if (qt_synthesize(reinterpret_cast<qt_context*>(handle), &job, &audio) != QT_STATUS_OK ||
            !audio.samples || audio.n_samples <= 0 || audio.n_samples > 85 * rate ||
            audio.sample_rate != rate || audio.channels != 1) return nullptr;
        auto out = env->NewFloatArray(audio.n_samples);
        if (out) env->SetFloatArrayRegion(out, 0, audio.n_samples, audio.samples);
        return out;
    } catch (...) { return nullptr; }
}
