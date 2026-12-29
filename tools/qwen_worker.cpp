// Private binary stdin/stdout bridge for VideoVoice. No network or temporary audio files.
// Build separately for CPU and Vulkan. The CPU binary has no dependency on vulkan-1.dll.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cmath>
#include <vector>
#include <string>
#include <fcntl.h>
#include <io.h>
#include "qwen.h"

static const char* speakers[] = {
    "vivian", "serena", "ono_anna", "sohee", "uncle_fu", "dylan", "eric", "ryan", "aiden"
};

// Both sizes of Base speak the same length-prefixed protocol. Operation 1
// turns 24 kHz mono PCM into a reusable embedding and optional codec frames.
static bool extract_ref(qt_context* model, uint32_t n, bool with_codes) {
    if (n < 3*24000 || n > 30*24000) return false;
    std::vector<float> pcm(n);
    if (std::fread(pcm.data(), sizeof(float), n, stdin) != n) return false;
    qt_voice_ref ref{};
    if (qt_extract_voice_ref(model, pcm.data(), static_cast<int>(n), &ref) != QT_STATUS_OK) return false;
    const uint32_t dim = ref.ref_spk_dim, frames = with_codes ? ref.ref_T : 0, k = ref.num_codebooks;
    uint32_t header[] = {3 + dim + frames*k, dim, frames, k};
    bool ok = std::fwrite(header, 4, 4, stdout) == 4 &&
              std::fwrite(ref.ref_spk_emb, 4, dim, stdout) == dim &&
              (!frames || std::fwrite(ref.ref_codes, 4, frames*k, stdout) == frames*k) &&
              std::fflush(stdout) == 0;
    qt_voice_ref_free(&ref);
    return ok;
}

struct Prompt {
    std::string transcript;
    std::vector<float> embedding;
    std::vector<int32_t> codes;
    bool read(qt_tts_params& job, uint32_t dimension) {
        uint32_t meta[4];
        if (std::fread(meta, 4, 4, stdin) != 4) return false;
        const uint32_t size=meta[0], dim=meta[1], frames=meta[2], k=meta[3];
        if (size>1600 || dim!=dimension || frames>375 || k!=16 || (size>0)!=(frames>0)) return false;
        embedding.resize(dim);
        codes.resize(frames*k);
        transcript.resize(size);
        if (std::fread(embedding.data(),4,dim,stdin)!=dim ||
            (frames && std::fread(codes.data(),4,codes.size(),stdin)!=codes.size()) ||
            (size && std::fread(transcript.data(),1,size,stdin)!=size)) return false;
        for (float x: embedding) if (!std::isfinite(x) || std::abs(x)>1000) return false;
        for (int c: codes) if (c<0 || c>=2048) return false;
        job.ref_spk_emb = embedding.data();
        job.ref_spk_dim = dim;
        if (size) {
            job.ref_codes = codes.data();
            job.ref_T = frames;
            job.ref_text = transcript.c_str();
        }
        return true;
    }
};

int main(int argc, char** argv) {
    const bool benchmark = argc == 2 && std::strcmp(argv[1], "--benchmark") == 0;
    const bool large = argc == 3 && (std::strcmp(argv[1], "--preset17") == 0 ||
                                     std::strcmp(argv[1], "--clone17") == 0);
    const bool clone = (argc == 2 && std::strcmp(argv[1], "--clone") == 0) ||
                       (large && std::strcmp(argv[1], "--clone17") == 0);
    if (argc != 1 && !large && !benchmark && !clone) return 1;
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    qt_init_params params{};
    qt_init_default_params(&params);
    params.talker_path = clone ? "qwen-talker-0.6b-base-Q8_0.gguf" : "qwen-talker-0.6b-customvoice-Q8_0.gguf";
    params.codec_path = "qwen-tokenizer-12hz-Q8_0.gguf";
    if (large) {
        params.talker_path = clone ? "qwen-talker-1.7b-base-Q8_0.gguf" : "qwen-talker-1.7b-customvoice-Q8_0.gguf";
        params.codec_path = argv[2];  // relative path to the shared, actively selected tokenizer
    }
#ifdef VV_VULKAN
    params.device = "Vulkan0";
    params.use_fa = false;
    params.clamp_fp16 = true;
#else
    params.device = "CPU";
#endif
    qt_context* model = qt_init(&params);
    if (!model) return 2;
    int status = 0;
    // Single producer, single consumer. Frames use little-endian uint32 values.
    uint32_t request[3];
    while (std::fread(request, 1, sizeof(request), stdin) == sizeof(request)) {
        const uint32_t length = request[0], voice = request[1], limit = request[2];
        if (clone && voice == 1) {
            if (!extract_ref(model,length,limit!=0)) { status=5; break; }
            continue;
        }
        if (length == 0 || length > 4096 || voice >= 9 || limit < 16 || limit > 1024) {
            status = 3;
            break;
        }
        std::string text(length, '\0');
        if (std::fread(text.data(), 1, length, stdin) != length) break;
        qt_tts_params job{};
        qt_tts_default_params(&job);
        // Only the isolated benchmark process uses a deterministic sample.
        if (benchmark) job.seed = 42;
        job.text = text.c_str();
        job.lang = "Chinese";
        Prompt prompt;
        if (clone) {
            if (voice!=0 || !prompt.read(job, large ? 2048 : 1024)) { status=6; break; }
        } else {
            job.speaker = speakers[voice];
        }
        job.max_new_tokens = static_cast<int>(limit);
        qt_audio audio{};
        const qt_status result = qt_synthesize(model, &job, &audio);
        if (result != QT_STATUS_OK || audio.n_samples < 1 || audio.sample_rate != 24000 ||
            audio.channels != 1 || !audio.samples) {
            qt_audio_free(&audio);
            status = 4;
            break;
        }
        const uint32_t samples = static_cast<uint32_t>(audio.n_samples);
        const bool sent = std::fwrite(&samples, sizeof(samples), 1, stdout) == 1 &&
            std::fwrite(audio.samples, sizeof(float), samples, stdout) == samples &&
            std::fflush(stdout) == 0;
        qt_audio_free(&audio);
        if (!sent) break;
    }
    qt_free(model);
    return status;
}
