#!/usr/bin/env python3
"""Build the portable Linux x64 tarball (LarrysSongs-linux-x64.tar.gz).

On Linux with Python 3.10+:

    python3 build_linux.py

This downloads pinned Linux helper binaries (yt-dlp, FFmpeg, Node.js) and
bundles them with server.py, the static UI and a `larrys-songs` launcher into:

    dist/LarrysSongs-linux-x64.tar.gz

Extract the tarball and run ./larrys-songs. The only system requirement is
Python 3 (preinstalled on most desktop Linux distributions). Helpers are
cached in build/cache/.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_DIR = ROOT / "build"
CACHE_DIR = BUILD_DIR / "cache"
DIST_DIR = ROOT / "dist"
PACKAGE_NAME = "LarrysSongs-linux-x64"
OUTPUT_NAME = f"{PACKAGE_NAME}.tar.gz"

# Pinned versions (keep in sync with build_exe.py).
YTDLP_VERSION = "2026.12.12"
YTDLP_URL = f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/yt-dlp_linux"
YTDLP_SUMS_URL = (
    f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/SHA2-256SUMS"
)

NODE_VERSION = "v24.24.0"
NODE_TARBALL = f"node-{NODE_VERSION}-linux-x64.tar.xz"
NODE_URL = f"https://nodejs.org/dist/{NODE_VERSION}/{NODE_TARBALL}"
NODE_SUMS_URL = f"https://nodejs.org/dist/{NODE_VERSION}/SHASUMS256.txt"

# yt-dlp's official FFmpeg builds: static GPL build includes libmp3lame.
FFMPEG_URL = (
    "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-linux64-gpl.tar.xz"
)

UA = "LarrysSongs-Linux-Build/1.0"

LAUNCHER = """#!/usr/bin/env bash
# Larry's Songs - portable Linux launcher. Starts the local server and opens your browser.
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Larry's Songs needs Python 3. Install it with your package manager (for example: sudo apt install python3), then run ./larrys-songs again." >&2
  exit 1
fi
exec python3 "$DIR/server.py" "$@"
"""

PACKAGE_README = """Larry's Songs for Linux x64
===========================

Everything needed to run is bundled: yt-dlp, FFmpeg, Node.js and the web UI.
You only need Python 3, which comes preinstalled on most desktop Linux systems.

Quick start
-----------
1. Extract this archive:
     tar -xzf LarrysSongs-linux-x64.tar.gz
2. Enter the folder:
     cd LarrysSongs-linux-x64
3. Start the app:
     ./larrys-songs

The local server starts and opens http://127.0.0.1:8765 in your browser.
Useful flags:
  ./larrys-songs --no-browser --port 8765   # headless / custom port
  ./larrys-songs --self-test                # verify bundled tools
  ./larrys-songs --version                  # print version

Caches and downloaded audio live in ~/.cache/larrys-songs unless you set
LARRYS_SONGS_CACHE.

Personal use only. Respect copyright law and the terms of service of Spotify
and YouTube.
"""


def log(message: str) -> None:
    print(f"[build-linux] {message}", flush=True)


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8", "replace")


def checksum_from_sums(text: str, filename: str) -> str | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
            candidate = parts[0].strip().lower()
            if len(candidate) == 64 and all(c in "0123456789abcdef" for c in candidate):
                return candidate
    return None


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path, expected_sha256: str | None, label: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size > 1024 * 1024:
        if not expected_sha256 or sha256_of(destination) == expected_sha256:
            size_mb = destination.stat().st_size / (1024 * 1024)
            log(f"{label}: using cached {destination.name} ({size_mb:.1f} MB)")
            return
        log(f"{label}: cached file checksum mismatch, re-downloading")
        destination.unlink()

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    log(f"{label}: downloading {url}")
    started = time.time()
    digest = hashlib.sha256()
    total = 0
    next_report = 16 * 1024 * 1024
    try:
        with urllib.request.urlopen(request, timeout=120) as response, open(temporary, "wb") as out:
            while True:
                chunk = response.read(1024 * 512)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                total += len(chunk)
                if total >= next_report:
                    elapsed = max(0.1, time.time() - started)
                    log(f"{label}: {total / (1024 * 1024):.1f} MB ({total / (1024 * 1024) / elapsed:.1f} MB/s)")
                    next_report += 16 * 1024 * 1024
        actual = digest.hexdigest()
        if expected_sha256 and actual != expected_sha256.lower():
            raise RuntimeError(
                f"{label}: SHA-256 mismatch for {destination.name}\n"
                f"  expected {expected_sha256}\n  actual   {actual}"
            )
        os.replace(temporary, destination)
        log(f"{label}: saved {destination.name} ({total / (1024 * 1024):.1f} MB, sha256 {actual[:16]}...)")
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def extract_tar_member(tar_path: Path, member_ending: str, destination: Path) -> None:
    with tarfile.open(tar_path, "r:*") as archive:
        matches = [
            member
            for member in archive.getmembers()
            if member.isfile() and member.name.replace("\\", "/").endswith(member_ending)
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"Expected exactly one '{member_ending}' in {tar_path.name}, found {[m.name for m in matches]}"
            )
        source = archive.extractfile(matches[0])
        if source is None:
            raise RuntimeError(f"Could not read '{matches[0].name}' from {tar_path.name}")
        temporary = destination.with_suffix(destination.suffix + ".part")
        with source, open(temporary, "wb") as out:
            shutil.copyfileobj(source, out, length=1024 * 1024)
        os.replace(temporary, destination)


def prepare_ytdlp() -> Path:
    destination = CACHE_DIR / "yt-dlp-linux"
    sums = fetch_text(YTDLP_SUMS_URL)
    checksum = checksum_from_sums(sums, "yt-dlp_linux")
    if not checksum:
        raise RuntimeError("Could not find yt-dlp_linux in SHA2-256SUMS")
    download(YTDLP_URL, destination, checksum, "yt-dlp")
    return destination


def prepare_node() -> Path:
    destination = CACHE_DIR / "node-linux"
    tar_path = CACHE_DIR / NODE_TARBALL
    sums = fetch_text(NODE_SUMS_URL)
    checksum = checksum_from_sums(sums, NODE_TARBALL)
    if not checksum:
        raise RuntimeError(f"Could not find {NODE_TARBALL} in Node.js SHASUMS256.txt")
    download(NODE_URL, tar_path, checksum, "node")
    if destination.is_file() and destination.stat().st_size > 20 * 1024 * 1024:
        log("node: using cached node-linux")
    else:
        extract_tar_member(tar_path, "/bin/node", destination)
        log(f"node: extracted node ({destination.stat().st_size / (1024 * 1024):.1f} MB)")
    return destination


def prepare_ffmpeg() -> Path:
    destination = CACHE_DIR / "ffmpeg-linux"
    tar_path = CACHE_DIR / "ffmpeg-linux64-gpl.tar.xz"
    if destination.is_file() and destination.stat().st_size > 20 * 1024 * 1024:
        log("ffmpeg: using cached ffmpeg-linux")
        return destination
    download(FFMPEG_URL, tar_path, None, "ffmpeg")
    extract_tar_member(tar_path, "/bin/ffmpeg", destination)
    if destination.stat().st_size < 20 * 1024 * 1024:
        raise RuntimeError("Extracted ffmpeg looks too small - download may be corrupt.")
    log(f"ffmpeg: extracted ffmpeg ({destination.stat().st_size / (1024 * 1024):.1f} MB)")
    return destination


def _tar_filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    return info


def build(clean: bool = False) -> Path:
    if sys.platform != "linux" or os.uname().machine not in ("x86_64", "amd64"):
        raise SystemExit(
            "LarrysSongs-linux-x64.tar.gz must be built on Linux x86_64.\n"
            "Let GitHub Actions build it from .github/workflows/release.yml."
        )

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    staging = DIST_DIR / PACKAGE_NAME
    output = DIST_DIR / OUTPUT_NAME
    if clean:
        shutil.rmtree(staging, ignore_errors=True)
        try:
            output.unlink()
        except OSError:
            pass
    shutil.rmtree(staging, ignore_errors=True)

    ytdlp = prepare_ytdlp()
    node = prepare_node()
    ffmpeg = prepare_ffmpeg()

    static_dir = ROOT / "static"
    if not (static_dir / "index.html").is_file():
        raise SystemExit(f"Static UI not found in {static_dir}")

    staging.mkdir(parents=True)
    shutil.copy2(ROOT / "server.py", staging / "server.py")
    shutil.copytree(static_dir, staging / "static")
    bin_dir = staging / "bin"
    bin_dir.mkdir()
    for source, name in ((ytdlp, "yt-dlp"), (ffmpeg, "ffmpeg"), (node, "node")):
        target = bin_dir / name
        shutil.copy2(source, target)
        target.chmod(0o755)

    launcher = staging / "larrys-songs"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    launcher.chmod(0o755)
    (staging / "README.txt").write_text(PACKAGE_README, encoding="utf-8")

    log(f"packaging {output.name} ...")
    temporary = output.with_suffix(output.suffix + ".part")
    try:
        with tarfile.open(temporary, "w:gz", compresslevel=6) as archive:
            archive.add(staging, arcname=PACKAGE_NAME, filter=_tar_filter)
        os.replace(temporary, output)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise

    size_mb = output.stat().st_size / (1024 * 1024)
    log(f"output: {output} ({size_mb:.1f} MB)")
    log(f"sha256: {sha256_of(output)}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the portable Linux x64 tarball for Larry's Songs.")
    parser.add_argument("--clean", action="store_true", help="remove previous staging/tarball before building")
    args = parser.parse_args()
    try:
        build(clean=args.clean)
    except urllib.error.URLError as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
