#!/usr/bin/env python3
"""Build the portable LarrysSongs.exe (Windows x64) with PyInstaller.

On Windows with Python 3.10+:

    python -m pip install pyinstaller
    python build_exe.py

This downloads pinned helper binaries (yt-dlp, FFmpeg, Node.js), bundles them
with server.py and the static UI into a single self-contained EXE, and writes:

    dist/LarrysSongs.exe

Double-clicking the EXE starts the local server and opens the browser. Nothing
needs to be installed on the target PC. Helpers are cached in build/cache/.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
BUILD_DIR = ROOT / "build"
CACHE_DIR = BUILD_DIR / "cache"
DIST_DIR = ROOT / "dist"

# Pinned versions (update deliberately and re-run the smoke test).
YTDLP_VERSION = "2026.12.12"
YTDLP_URL = f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/yt-dlp.exe"
YTDLP_SUMS_URL = (
    f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/SHA2-256SUMS"
)

NODE_VERSION = "v24.24.0"
NODE_ZIP_URL = f"https://nodejs.org/dist/{NODE_VERSION}/node-{NODE_VERSION}-win-x64.zip"
NODE_SUMS_URL = f"https://nodejs.org/dist/{NODE_VERSION}/SHASUMS256.txt"

# yt-dlp's official FFmpeg builds: static GPL build includes libmp3lame.
FFMPEG_URL = (
    "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-win64-gpl.zip"
)

UA = "LarrysSongs-Windows-Build/1.0"


def log(message: str) -> None:
    print(f"[build] {message}", flush=True)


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


def extract_member(zip_path: Path, member_ending: str, destination: Path) -> None:
    """Extract the single zip member whose path ends with member_ending."""
    with zipfile.ZipFile(zip_path) as archive:
        matches = [
            name
            for name in archive.namelist()
            if name.replace("\\", "/").endswith(member_ending)
            and not name.endswith("/")
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"Expected exactly one '{member_ending}' in {zip_path.name}, found {matches}"
            )
        temporary = destination.with_suffix(destination.suffix + ".part")
        with archive.open(matches[0]) as source, open(temporary, "wb") as out:
            shutil.copyfileobj(source, out, length=1024 * 1024)
        os.replace(temporary, destination)


def prepare_ytdlp() -> Path:
    destination = CACHE_DIR / "yt-dlp.exe"
    sums = fetch_text(YTDLP_SUMS_URL)
    checksum = checksum_from_sums(sums, "yt-dlp.exe")
    if not checksum:
        raise RuntimeError("Could not find yt-dlp.exe in SHA2-256SUMS")
    download(YTDLP_URL, destination, checksum, "yt-dlp")
    return destination


def prepare_node() -> Path:
    destination = CACHE_DIR / "node.exe"
    zip_path = CACHE_DIR / "node-win-x64.zip"
    zip_name = f"node-{NODE_VERSION}-win-x64.zip"
    sums = fetch_text(NODE_SUMS_URL)
    checksum = checksum_from_sums(sums, zip_name)
    if not checksum:
        raise RuntimeError(f"Could not find {zip_name} in Node.js SHASUMS256.txt")
    download(NODE_ZIP_URL, zip_path, checksum, "node")
    if not destination.is_file() or destination.stat().st_size < 20 * 1024 * 1024:
        extract_member(zip_path, "/node.exe", destination)
        log(f"node: extracted node.exe ({destination.stat().st_size / (1024 * 1024):.1f} MB)")
    else:
        log("node: using cached node.exe")
    return destination


def prepare_ffmpeg() -> Path:
    destination = CACHE_DIR / "ffmpeg.exe"
    zip_path = CACHE_DIR / "ffmpeg-win64-gpl.zip"
    if destination.is_file() and destination.stat().st_size > 20 * 1024 * 1024:
        log("ffmpeg: using cached ffmpeg.exe")
        return destination
    download(FFMPEG_URL, zip_path, None, "ffmpeg")
    extract_member(zip_path, "/bin/ffmpeg.exe", destination)
    if destination.stat().st_size < 20 * 1024 * 1024:
        raise RuntimeError("Extracted ffmpeg.exe looks too small — download may be corrupt.")
    log(f"ffmpeg: extracted ffmpeg.exe ({destination.stat().st_size / (1024 * 1024):.1f} MB)")
    return destination


def ensure_pyinstaller() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import PyInstaller; print(PyInstaller.__version__)"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(
            "PyInstaller is not installed. Run:\n"
            f"  {sys.executable} -m pip install pyinstaller"
        )
    log(f"PyInstaller {result.stdout.strip()}")


def build(clean: bool = False) -> Path:
    if os.name != "nt":
        raise SystemExit(
            "LarrysSongs.exe must be built on Windows (PyInstaller cannot cross-compile).\n"
            "Let GitHub Actions build it from .github/workflows/build-exe.yml, or run\n"
            "this script on a Windows PC with Python 3.10+."
        )

    ensure_pyinstaller()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if clean:
        for path in (BUILD_DIR / "work", BUILD_DIR / "spec", DIST_DIR):
            shutil.rmtree(path, ignore_errors=True)

    ytdlp = prepare_ytdlp()
    node = prepare_node()
    ffmpeg = prepare_ffmpeg()

    static_dir = ROOT / "static"
    if not (static_dir / "index.html").is_file():
        raise SystemExit(f"Static UI not found in {static_dir}")

    sep = os.pathsep  # ';' on Windows
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--noupx",
        "--name",
        "LarrysSongs",
        "--icon",
        str(ASSETS_DIR / "larrys-songs.ico"),
        "--version-file",
        str(ASSETS_DIR / "version_info.txt"),
        "--add-data",
        f"{static_dir}{sep}static",
        "--add-binary",
        f"{ytdlp}{sep}.",
        "--add-binary",
        f"{ffmpeg}{sep}.",
        "--add-binary",
        f"{node}{sep}.",
        "--paths",
        str(ROOT),
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "work"),
        "--specpath",
        str(BUILD_DIR / "spec"),
        str(ROOT / "server.py"),
    ]

    log("running PyInstaller:")
    log("  " + " ".join(command))
    started = time.time()
    subprocess.run(command, cwd=str(ROOT), check=True)
    output = DIST_DIR / "LarrysSongs.exe"
    if not output.is_file():
        raise SystemExit(f"Build finished but {output} was not created.")
    size_mb = output.stat().st_size / (1024 * 1024)
    log(f"done in {time.time() - started:.1f}s")
    log(f"output: {output} ({size_mb:.1f} MB)")
    log(f"sha256: {sha256_of(output)}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the portable LarrysSongs.exe for Windows.")
    parser.add_argument("--clean", action="store_true", help="remove PyInstaller work/spec/dist folders first")
    args = parser.parse_args()
    try:
        build(clean=args.clean)
    except urllib.error.URLError as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
