#pragma once

#include "ggml-cpu.h"
#include <cstdlib>
#include <cstring>
#include <memory>
#include <vector>

// A backend borrows its pool. The context destroys it after joining the worker
// and releasing both the talker and codec, which share the same CPU backend.
using MobilePool = std::unique_ptr<ggml_threadpool, decltype(&ggml_threadpool_free)>;

static void mobile_start_pool(BackendPair bp, MobilePool& pool) {
    if (bp.has_gpu) return;
    auto params = ggml_threadpool_params_default(backend_cpu_n_threads());
    params.poll = 1;
    pool.reset(ggml_threadpool_new(&params));
    if (pool) ggml_backend_cpu_set_threadpool(bp.cpu_backend, pool.get());
}

// Speech generation never needs the speaker encoder's large scratch buffer.
// Release it before encoding reference codes or starting the next utterance.
static bool mobile_extract_embedding(PipelineTTS* pt, BackendPair bp, const float* audio,
                                     int count, std::vector<float>& embedding) {
    std::unique_ptr<ggml_backend_sched, decltype(&ggml_backend_sched_free)>
        scratch(backend_sched_new(bp, 4096), ggml_backend_sched_free);
    return scratch && speaker_encoder_extract(&pt->speaker_encoder, scratch.get(), audio, count, embedding);
}

static qt_status mobile_embedding_only(qt_voice_ref* out, const std::vector<float>& embedding) {
    const size_t bytes = embedding.size() * sizeof(float);
    out->ref_spk_emb = static_cast<float*>(std::malloc(bytes));
    if (!out->ref_spk_emb) return QT_STATUS_OOM;
    std::memcpy(out->ref_spk_emb, embedding.data(), bytes);
    out->ref_spk_dim = static_cast<int>(embedding.size());
    return QT_STATUS_OK;
}

// Creating an ICL profile is the only time Android encodes a waveform. Its
// scratch space scales with the reference length (up to 30 seconds). The
// worker runs this between jobs, so the decoder can keep its own scheduler.
static std::vector<int32_t> mobile_encode_reference(PipelineCodec* codec, const float* audio, int count) {
    auto scratch = backend_sched_new(codec->bp, 4096);
    if (!scratch) return {};
    struct RestoreDecoder {
        PipelineCodec* pc;
        ggml_backend_sched_t decoder;
        ~RestoreDecoder() {
            ggml_backend_sched_free(pc->sched);
            pc->sched = decoder;
            pc->qenc_sem_host = {};
            pc->qenc_aco_host = {};
            pc->qenc_host_ready = false;
            if (pc->enc_loaded) {
                quant_encode_free(&pc->qenc);
                enc_down_free(&pc->enc_downsample);
                enc_trans_free(&pc->enc_transformer);
                seanet_encoder_free(&pc->seanet);
                pc->enc_loaded = false;
            }
        }
    } restore{codec, codec->sched};
    codec->sched = scratch;
    return pipeline_codec_encode(codec, audio, count);
}
