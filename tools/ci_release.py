"""VideoVoice release gates for GitHub-hosted Windows runners. Standard library only."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
REPO = "ZhiBai6/VideoVoice"
FEED = "VideoVoice.json"
SUMS = "SHA256SUMS.txt"
INITIAL_ZIP = "ab9a567172a974f9d388d891f9a12d7b6917d320dc8e11ec53a138920437798e"
PART = r"(?:0|[1-9][0-9]{0,4})"
TAG = re.compile(rf"v({PART}\.{PART}\.{PART})")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_tag(value):
    match = TAG.fullmatch(value)
    require(match, "Expected a stable tag such as v1.0.1 (three numbers, no leading zeroes).")
    return match.group(1)


def upgrade(version, previous):
    require(tuple(map(int, version.split("."))) > tuple(map(int, previous.split("."))),
            "The release must be newer than the latest signed public release.")


def release_version():
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and
            os.environ.get("GITHUB_REPOSITORY_ID") == "1511996555" and
            os.environ.get("GITHUB_EVENT_NAME") == "push" and
            os.environ.get("GITHUB_REF_TYPE") == "tag" and
            os.environ.get("GITHUB_REF") == "refs/tags/" + os.environ["GITHUB_REF_NAME"],
            "Only a tag push to the official repository may publish.")
    return parse_tag(os.environ["GITHUB_REF_NAME"])


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def stamp(file, version):
    parse_tag("v" + version)
    updated, count = re.subn(r"""(?m)^VERSION\s*=\s*['"][0-9.]+['"]$""",
                             f"VERSION='{version}'", file.read_text("utf8"))
    require(count == 1, "Cannot set app_version.VERSION.")
    file.write_text(updated, encoding="utf8", newline="\n")


def native_sources(build):
    # Use the same verified, unmodified sources as Android, without Android's CPU patches.
    pins = runpy.run_path(str(ROOT / "android/prepare.py"))["NATIVE"]
    build.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build) as directory:
        for name in ("qwentts.cpp", "ggml"):
            revision, digest = pins[name]
            url = f"https://codeload.github.com/ServeurpersoCom/{name}/tar.gz/{revision}"
            package = Path(directory) / (name + ".tar.gz")
            with urlopen(url, timeout=180) as stream, package.open("xb") as output:
                shutil.copyfileobj(stream, output)
            require(sha(package) == digest, f"Unexpected source archive for {name}")
            with tarfile.open(package) as archive:
                archive.extractall(directory, members=(m for m in archive if m.isfile()), filter="data")
            dest = build / "upstream"
            if name == "ggml":
                dest = dest / "ggml"
            (Path(directory) / f"{name}-{revision}").rename(dest)


def prepare(archive):
    if os.environ.get("GITHUB_EVENT_NAME") == "push" and os.environ.get("GITHUB_REF_TYPE") == "tag":
        stamp(ROOT / "src/app_version.py", release_version())
    require(sha(archive) == INITIAL_ZIP, "The pinned v1.0.0 backend archive has changed.")
    # Older workers only accept 0.6B. Rebuild both workers from the checked-out bridge.
    with ZipFile(archive) as package, (ROOT / "backends/ffmpeg.exe").open("xb") as output:
        output.write(package.read("VideoVoice/backends/ffmpeg.exe"))
    native_sources(ROOT / ".build/qwen")


def smoke():
    version = (ROOT / "backends/version.txt").read_text("ascii").strip()
    parse_tag("v" + version)
    if os.environ.get("GITHUB_EVENT_NAME") == "push" and os.environ.get("GITHUB_REF_TYPE") == "tag":
        require(version == release_version(), "Packaged version mismatch.")
    subprocess.run([str(ROOT / "VideoVoice.exe"), "--check-upgrade", version],
                   check=True, timeout=90)
    print("Startup check passed for", version)


def verified(path):
    require(0 < path.stat().st_size <= 2097152, "Unexpected feed length.")
    result = subprocess.run([str(ROOT / "backends/VideoVoice.Update.exe"), "--verify"],
                            input=path.read_bytes(), capture_output=True, timeout=30)
    require(result.returncode == 0, "Release signature or file inventory did not verify.")
    return json.loads(result.stdout)


def gh(*args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf8",
                            errors="replace", timeout=900)
    if result.returncode:
        raise RuntimeError(result.stderr[-1200:] or "GitHub CLI request failed")
    return result.stdout.strip()


def api(route, *args):
    return json.loads(gh("api", f"repos/{REPO}/{route}", *args))


def check_remote(version):
    require(api(f"commits/v{version}")["sha"] == os.environ["GITHUB_SHA"],
            "Tag moved after the workflow started.")
    latest = api("releases/latest")
    require(not latest["draft"] and not latest["prerelease"], "Missing previous stable release.")
    previous = parse_tag(latest["tag_name"])
    upgrade(version, previous)
    return previous


def base():
    version = release_version()
    previous = check_remote(version)
    folder = ROOT / "base"
    folder.mkdir()
    gh("release", "download", "v" + previous, "--repo", REPO, "--pattern", FEED, "--dir", str(folder))
    require(verified(folder / FEED)["version"] == previous, "Previous signed version mismatch.")
    (ROOT / "dist").mkdir()
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
        print("version=" + version, file=output)
        print("previous=" + previous, file=output)


def validate_archive(path, package, current, previous=None):
    require(path.name == package["name"] and path.stat().st_size == package["size"]
            and sha(path) == package["sha256"], "Package digest mismatch.")
    files = {e["path"]: e for e in current["files"]}
    old = {e["path"]: e for e in previous["files"]} if previous else {}
    expected = {key for key, item in files.items() if old.get(key) != item}
    seen = set()
    with ZipFile(path) as archive:
        for member in archive.infolist():
            name = member.filename
            if not previous:
                require(name.startswith("VideoVoice/"), "Missing application directory.")
                name = name.removeprefix("VideoVoice/")
                if name == "models/qwen3-tts-0.6b/LICENSE":
                    continue
            require(name in expected and name not in seen, "Unexpected or duplicate entry: " + name)
            seen.add(name)
            with archive.open(member) as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            require(files[name]["sha256"] == digest and files[name]["size"] == member.file_size,
                    "Damaged member: " + name)
        require(archive.read(("" if previous else "VideoVoice/") + "backends/version.txt")
                .decode("ascii").strip() == current["version"], "Invalid version marker.")
    require(seen == expected and "VideoVoice.exe" in seen, "Incomplete package.")


def seal():
    version = release_version()
    folder = ROOT / "dist" / ("VideoVoice-" + version)
    current = verified(folder / FEED)
    previous = verified(ROOT / "base" / FEED)
    upgrade(version, previous["version"])
    require(current["version"] == version and current["patch"]
            and current["patch"]["from"] == previous["version"], "Invalid incremental update.")
    full = folder / current["full"]["name"]
    patch = folder / current["patch"]["name"]
    validate_archive(full, current["full"], current)
    validate_archive(patch, current["patch"], current, previous)
    require(sha(ROOT / "inbox/VideoVoice.zip") == current["full"]["sha256"],
            "Signed package differs from tested package.")
    files = (full, patch, folder / FEED)
    require(set(folder.iterdir()) == set(files), "Unexpected release file.")
    (folder / SUMS).write_text("".join(sha(f) + "  " + f.name + "\n" for f in files),
                               encoding="ascii", newline="\n")
    print(f"Verified full ZIP ({full.stat().st_size} bytes) and delta ({patch.stat().st_size} bytes).")


def publish():
    version = release_version()
    tag = "v" + version
    previous = check_remote(version)
    folder = ROOT / "signed"
    release = verified(folder / FEED)
    require(release["version"] == version and release["patch"] and release["patch"]["from"] == previous,
            "Mismatch with the latest release. Start a fresh build.")
    files = [folder / release[k]["name"] for k in ("full", "patch")] + [folder / FEED]
    for package, path in zip(("full", "patch"), files):
        require(sha(path) == release[package]["sha256"], "Signed artifact changed.")
    sums = "".join(sha(f) + "  " + f.name + "\n" for f in files)
    require((folder / SUMS).read_text("ascii") == sums, "Checksum list mismatch.")
    files.append(folder / SUMS)
    require(set(folder.iterdir()) == set(files), "Unexpected publication artifact.")
    notes = (f"Windows x64 完整本体请下载 **{files[0].name}**，解压后启动 VideoVoice.exe。\n\n"
             f"已安装 v{previous} 的用户可在“软件更新”中一键安装增量包。"
             "其他版本自动选用完整本体。保留模型、草稿、个人音色和导出作品。\n\n"
             f"[查看本次代码变更](https://github.com/{REPO}/compare/v{previous}...{tag})")
    # An existing release or draft stops the run. Never replace a published asset.
    gh("release", "create", tag, "--repo", REPO, "--draft", "--verify-tag",
       "--title", f"VideoVoice {tag} · Windows x64", "--notes", notes,
       *(str(f) for f in files))
    draft = json.loads(gh("release", "view", tag, "--repo", REPO,
                          "--json", "databaseId,isDraft,isPrerelease,tagName"))
    require(draft["isDraft"] and not draft["isPrerelease"] and draft["tagName"] == tag,
            "Unexpected release state.")
    route = f"releases/{int(draft['databaseId'])}"
    remote = api(route)
    assets = {item["name"]: item for item in remote["assets"]}
    require(remote["draft"] and remote["tag_name"] == tag and len(assets) == len(files),
            "Draft assets are incomplete.")
    for path in files:
        asset = assets[path.name]
        require(asset["state"] == "uploaded" and asset["size"] == path.stat().st_size and
                asset["digest"] == "sha256:" + sha(path), "Uploaded release asset mismatch.")
    require(check_remote(version) == previous, "Latest release changed while uploading.")
    result = api(route, "-X", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
    require(not result["draft"] and not result["prerelease"] and result["tag_name"] == tag,
            "GitHub did not confirm publication.")
    print(result["html_url"])


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]))
    else:
        {"smoke": smoke, "base": base, "seal": seal, "publish": publish}[sys.argv[1]]()
