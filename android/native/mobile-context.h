#pragma once

#include <utility>

// The Android worker admits a single utterance. Resize only between jobs, when
// no lane has live keys. Decode graphs hold views of these exact KV buffers.
static bool mobile_reserve_context(PipelineTTS* pt, int prompt, int limit) {
    constexpr int window = 256;  // talker_forward_decode graph bucket size
    constexpr int maximum = 2048;
    if (prompt <= 0 || limit <= 0 || prompt > maximum || limit > maximum - prompt)
        return false;
    const int capacity = (prompt + limit + window - 1) / window * window;
    if (capacity <= pt->talker_kv.max_seq_len) return true;
    if (pt->max_batch != 1) return false;

    // Keep the previous cache usable if allocating a larger one fails.
    KVCache next{};
    pt->talker_decode_graphs.resize(capacity / window);
    if (!kv_cache_init(&next, pt->talker.num_hidden_layers, pt->talker.num_key_value_heads,
                       pt->talker.head_dim, capacity, 1,
                       pt->use_flash_attn ? GGML_TYPE_F16 : GGML_TYPE_F32, pt->backend))
        return false;
    ggml_backend_sched_reset(pt->sched);
    for (auto& graph : pt->talker_decode_graphs) talker_decode_graph_free(&graph);
    kv_cache_free(&pt->talker_kv);
    pt->talker_kv = std::move(next);
    return true;
}
