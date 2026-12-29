"""Prepare the Android runtime only. No voice models are downloaded. Never touch the desktop installation."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

LOCAL = Path(__file__).resolve().parent / ".local"
CACHE = LOCAL / "downloads"
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
ENGINE = "sherpa-onnx-1.13.8.aar"
ENGINE_HASH = "633c24321e06b1fe79feafa03ea16cbc0f8a286641e2da3559bac91bdb13bd96"
NATIVE = {
    "qwentts.cpp": ("f7e9ad57e01b2fb6a3f55785d683e09a19cc0153",
                    "cafacf085110450f7d1699a79048d9b94da8281e9591645e43237f67e99de649"),
    "ggml": ("9b044a1dabb929ba14444fab3fdff5ddebe067ee",
             "e3f86f7a395835691648aa660bf9c3cb4b79f14d4a9cb978c3911d521be5fb60"),
}
SOURCES = LOCAL / "sources"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, name: str, expected: str) -> Path:
    target = CACHE / name
    if target.is_file() and digest(target) == expected:
        return target
    print("Downloading", name, flush=True)
    temp = target.with_suffix(".part")
    with urlopen(url, timeout=180) as response, temp.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    if digest(temp) != expected:
        raise ValueError(f"Unexpected SHA-256 for {name}. Check the upstream release.")
    os.replace(temp, target)
    return target


def sources() -> None:
    SOURCES.mkdir(parents=True, exist_ok=True)
    for name, (commit, expected) in NATIVE.items():
        src = SOURCES / name
        if (src / ".revision").is_file() and (src / ".revision").read_text() == commit:
            continue
        url = f"https://codeload.github.com/ServeurpersoCom/{name}/tar.gz/{commit}"
        package = fetch(url, f"{name}.tar.gz", expected)
        with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
            with tarfile.open(package, "r:gz") as archive:
                for item in archive:
                    if not item.isfile() or not item.name.startswith(f"{name}-{commit}/"):
                        continue
                    path = (Path(tmp) / item.name).resolve()
                    if not path.is_relative_to(Path(tmp).resolve()):
                        raise ValueError(item.name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(item) as reader, path.open("xb") as writer:
                        shutil.copyfileobj(reader, writer)
            checkout = Path(tmp) / f"{name}-{commit}"
            (checkout / ".revision").write_text(commit)
            if src.exists():
                src.rename(Path(tmp) / "previous")
            checkout.rename(src)


def mobile_sources() -> None:
    """Build a CPU-only mobile overlay, keeping the verified checkout intact."""
    mobile = SOURCES / "mobile"
    mobile.mkdir(exist_ok=True)
    edits = {
        # Both GGUF mappings outlive their weights. Share large immutable tensors
        # with the file cache. Retain a pending allocation per weight group for
        # wctx_alloc, and leave all converted and fused tensors on the copy path.
        "gguf-weights.h": [
            ("struct GGUFModel {", "struct GGUFModel {\n    ggml_backend_buffer_t mobile_weights;"),
            ("if (gf->gguf) {", """if (gf->mobile_weights) ggml_backend_buffer_free(gf->mobile_weights);
    if (gf->gguf) {"""),
            ("gf->meta        = meta;", """gf->meta = meta;
    gf->mobile_weights = ggml_backend_cpu_buffer_from_ptr(gf->mapping, gf->file_size);
    if (!gf->mobile_weights) { gf_close(gf); return false; }
    ggml_backend_buffer_set_usage(gf->mobile_weights, GGML_BACKEND_BUFFER_USAGE_WEIGHTS);"""),
            ("wctx->pending.push_back({ tensor, data, nbytes, 0 });", """
    if (nbytes >= 128 * 1024 && ggml_nbytes(tensor) == nbytes &&
        (name.rfind("talker.", 0) == 0 || name.rfind("code_pred.", 0) == 0 || !wctx->pending.empty())) {
        if (ggml_backend_tensor_alloc(gf.mobile_weights, tensor, const_cast<void*>(data)) != GGML_STATUS_SUCCESS)
            qt_throw("Cannot map CPU tensor");
    } else {
        wctx->pending.push_back({ tensor, data, nbytes, 0 });
    }"""),
        ],
        # Use the upstream separate Q/K/V path for the large talker. Keep the
        # small predictor fused because it runs 15 times per generated frame.
        "talker-weights.h": [
            ("a.qkv_w = gf_load_qkv_fused", 'a.qkv_w = strcmp(prefix, "talker") == 0 ? nullptr : gf_load_qkv_fused'),
        ],
        "pipeline-tts.cpp": [
            ('#include "talker-forward.h"', '#include "talker-forward.h"\n#include "mobile-context.h"'),
            ("pt->talker.head_dim, 4096,", "pt->talker.head_dim, 256,"),
            ("s.ref_codes_ptr, s.ref_codes_T, &s.prompt)) {", """s.ref_codes_ptr, s.ref_codes_T, &s.prompt) ||
        !mobile_reserve_context(pt, s.prompt.T_ctx, params->max_new_tokens)) {"""),
        ],
        # This header is private to the Android JNI library. Only ICL (reference
        # with a transcript) consumes the codec encoder's output.
        "qwen.h": [("struct qt_voice_ref * out);", "struct qt_voice_ref * out, bool encode);")],
        "qwen.cpp": [
            ("struct RefJob {", '#include "mobile-runtime.h"\nstruct RefJob {\n    bool encode;'),
            ("struct qt_context {", "struct qt_context {\n    MobilePool pool{nullptr, ggml_threadpool_free};"),
            ("if (!pipeline_tts_load(&q->pt,", """mobile_start_pool(q->bp, q->pool);
        if (!pipeline_tts_load(&q->pt,"""),
            ("struct qt_voice_ref * out) {", "struct qt_voice_ref * out, bool encode) {"),
            ("job.audio     = ref_audio_24k;", "job.encode = encode;\n    job.audio = ref_audio_24k;"),
            ("speaker_encoder_extract(&q->pt.speaker_encoder, q->pt.sched,",
             "mobile_extract_embedding(&q->pt, q->bp,"),
            ("pipeline_codec_encode(&q->pt.codec, job->audio, aligned_n)",
             "mobile_encode_reference(&q->pt.codec, job->audio, aligned_n)"),
            ("const int            aligned_n = (job->n_samples", """if (!job->encode) return mobile_embedding_only(job->out, emb);
        const int            aligned_n = (job->n_samples"""),
        ],
        # Android exposes logical CPUs to the process. Use up to four workers
        # without the desktop SMT heuristic. Only load the linked CPU backend.
        "backend.h": [
            ("ggml_backend_load_all();", "(void) ggml_backend_dev_count();"),
            ("std::thread::hardware_concurrency() / 2;", "std::thread::hardware_concurrency();"),
            ("return n > 0 ? n : 1;", "return n > 4 ? 4 : (n > 0 ? n : 1);"),
        ],
    }
    for original in (SOURCES / "qwentts.cpp/src").iterdir():
        if original.suffix not in (".h", ".cpp"):
            continue
        data = original.read_text(encoding="utf-8")
        for old, new in edits.get(original.name, []):
            if data.count(old) != 1:
                raise ValueError(f"Unexpected Qwen source layout in {original.name}")
            data = data.replace(old, new)
        target = mobile / original.name
        if not target.is_file() or target.read_text(encoding="utf-8") != data:
            target.write_text(data, encoding="utf-8", newline="\n")


def compile_native(abi: str) -> None:
    sdk = Path(os.getenv("ANDROID_HOME", str(LOCAL / "sdk")))
    ndk = Path(os.getenv("ANDROID_NDK_HOME", str(sdk / "ndk/29.0.14206865")))
    toolchain = ndk / "build/cmake/android.toolchain.cmake"
    if not toolchain.is_file():
        raise RuntimeError("Set ANDROID_NDK_HOME to the Android NDK r29 folder.")
    cmake_bin = sdk / "cmake/3.31.6/bin"
    search = str(cmake_bin) + os.pathsep + os.getenv("PATH", "")
    cmake = shutil.which("cmake", path=search)
    ninja = shutil.which("ninja", path=search)
    if not cmake or not ninja:
        raise RuntimeError("Install CMake 3.31.6 and Ninja or put them on PATH.")
    build = LOCAL / "obj" / abi
    subprocess.run([
        cmake, "-S", str(LOCAL.parent / "native"), "-B", str(build), "-G", "Ninja",
        f"-DCMAKE_MAKE_PROGRAM={Path(ninja).as_posix()}", f"-DCMAKE_TOOLCHAIN_FILE={toolchain.as_posix()}",
        f"-DANDROID_ABI={abi}", "-DANDROID_PLATFORM=android-26", "-DANDROID_STL=c++_static",
        f"-DSOURCES={SOURCES.as_posix()}", "-DCMAKE_BUILD_TYPE=Release",
    ], check=True)
    subprocess.run([cmake, "--build", str(build), "--target", "videovoice_qwen", "-j", "4"], check=True)
    out = LOCAL / "jniLibs" / abi
    out.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(build / "libvideovoice_qwen.so", out / "libvideovoice_qwen.so")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--abi", choices=("arm64-v8a", "x86_64"))
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    fetch(f"{RELEASES}v1.13.8/{ENGINE}", ENGINE, ENGINE_HASH)
    sources()
    mobile_sources()
    for arch in ([args.abi] if args.abi else ["x86_64", "arm64-v8a"]):
        compile_native(arch)
    print("Verified the Android engines. Models are installed separately on the device.")
