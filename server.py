#!/usr/bin/env python3
"""Larry's Songs Local - a self-hosted, Larry's Songs-themed Spotify -> MP3 320kbps downloader.

Reads public metadata from Spotify's embed pages, finds the matching audio on
YouTube with yt-dlp, converts it to 320 kbps MP3 with ffmpeg, and embeds HD
cover art + ID3 tags. Everything runs locally on 127.0.0.1.

Standard library only (plus the `yt-dlp` and `ffmpeg` binaries).
"""

from __future__ import annotations

import argparse
import errno
import http.client
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

IS_WINDOWS = os.name == "nt"
IS_FROZEN = bool(getattr(sys, "frozen", False))

if IS_FROZEN:
    # PyInstaller unpacks bundled static files and helper tools into _MEIPASS;
    # the Larry's Songs.exe itself lives next to it in the user's folder.
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)).resolve()
    EXE_DIR = Path(sys.executable).resolve().parent
else:
    BUNDLE_DIR = Path(__file__).resolve().parent
    EXE_DIR = BUNDLE_DIR

BASE_DIR = BUNDLE_DIR
STATIC_DIR = BUNDLE_DIR / "static"


def _default_cache_root() -> Path:
    configured = os.environ.get("LARRYS_SONGS_CACHE")
    if configured:
        return Path(configured).expanduser()
    if IS_WINDOWS:
        local_app_data = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_app_data:
            return Path(local_app_data) / "LarrysSongs"
    return Path.home() / ".cache" / "larrys-songs"


def _find_bundled_tool(name: str) -> str:
    """Find yt-dlp / ffmpeg bundled inside the EXE, sitting beside it, or on PATH."""
    exe_name = f"{name}.exe" if IS_WINDOWS else name
    candidates: list[Path] = []
    if IS_FROZEN:
        candidates += [BUNDLE_DIR / exe_name, EXE_DIR / exe_name]
    candidates += [BASE_DIR / "bin" / exe_name, BASE_DIR / exe_name]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name) or shutil.which(exe_name) or ""


CACHE_ROOT = _default_cache_root()
TRACK_CACHE = CACHE_ROOT / "tracks"
JOBS_DIR = CACHE_ROOT / "jobs"
TMP_DIR = CACHE_ROOT / "tmp"

HOST = os.environ.get("LARRYS_SONGS_HOST", "127.0.0.1")
PORT = int(os.environ.get("LARRYS_SONGS_PORT") or os.environ.get("PORT") or "8765")

YTDLP_BIN = os.environ.get("YTDLP_BIN") or _find_bundled_tool("yt-dlp")
FFMPEG_BIN = os.environ.get("FFMPEG_BIN") or _find_bundled_tool("ffmpeg")

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MAX_TRACKS_PER_JOB = 100
PAGE_SIZE = 100
JOB_TTL_SECONDS = 48 * 3600
TRACK_META_TTL = 30 * 24 * 3600
PLAYLIST_STATE_TTL = 15 * 60

META_DIR = CACHE_ROOT / "meta"
TRACK_META_DIR = META_DIR / "tracks"

# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #


class ApiError(Exception):
    """An error that should be shown to the user with a given HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def log(*args):
    print(time.strftime("[%H:%M:%S]"), *args, flush=True)


def clean_text(value, max_len: int = 300) -> str:
    if value is None:
        return ""
    text = str(value).replace("\xa0", " ")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:max_len]


def safe_filename(name: str, max_len: int = 120) -> str:
    """Turn arbitrary text into a safe filename (no extension logic here)."""
    name = unicodedata.normalize("NFC", str(name or ""))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name[:max_len].strip(" .")
    return name or "untitled"


def http_get(url: str, timeout: float = 20, max_bytes: int = 8_000_000, headers=None):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("response too large")
        return resp.geturl(), resp.headers.get("Content-Type", ""), data


# --------------------------------------------------------------------------- #
# Spotify metadata (public embed pages, no account or API key needed)
# --------------------------------------------------------------------------- #

SPOTIFY_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z]{2,3}(?:-[a-z]{2,4})?/)?|spotify:)"
    r"(track|album|playlist|artist)[/:]([A-Za-z0-9]{10,40})",
    re.I,
)


def valid_cover_url(url) -> bool:
    if not isinstance(url, str) or not url:
        return False
    try:
        p = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if p.scheme != "https" or not p.hostname:
        return False
    host = p.hostname.lower()
    return (
        host == "i.scdn.co"
        or host.endswith(".scdn.co")
        or host == "scdn.co"
        or host.endswith(".spotifycdn.com")
    )


def valid_preview_url(url) -> bool:
    if not isinstance(url, str) or not url:
        return False
    try:
        p = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if p.scheme != "https" or not p.hostname:
        return False
    host = p.hostname.lower()
    return host.endswith(".scdn.co") or host == "scdn.co" or host.endswith(".spotifycdn.com")


def upgrade_cover_url(url: str) -> str:
    """Spotify image ids encode their size - request the 640x640 variant."""
    if not url:
        return ""
    return re.sub(r"(ab67616d)[0-9a-f]{8}", r"\g<1>0000b273", url)


def pick_cover(sources, fallback: str = "") -> str:
    best_url, best_w = "", -1
    for src in sources or []:
        if not isinstance(src, dict):
            continue
        url = src.get("url")
        if not valid_cover_url(url):
            continue
        width = src.get("maxWidth") or src.get("width") or 0
        try:
            width = int(width)
        except (TypeError, ValueError):
            width = 0
        if width > best_w:
            best_url, best_w = url, width
    return upgrade_cover_url(best_url) if best_url else fallback


def entity_cover(entity: dict) -> str:
    visual = (entity.get("visualIdentity") or {}).get("image") or []
    cover = pick_cover(visual)
    if not cover:
        cover = pick_cover((entity.get("coverArt") or {}).get("sources"))
    return cover


def _extract_embed_session(payload: dict) -> dict:
    """Pull the anonymous web-player session out of an embed page payload."""
    try:
        state = payload["props"]["pageProps"]["state"]
    except Exception:
        return {}
    settings = state.get("settings") or {}
    sess = settings.get("session") or {}
    token = sess.get("accessToken") if isinstance(sess.get("accessToken"), str) else ""
    client_id = settings.get("clientId") or ""
    if not client_id:
        try:
            client_id = payload["props"]["pageProps"]["config"]["clientId"]
        except Exception:
            client_id = ""
    try:
        expires_at = float(sess.get("accessTokenExpirationTimestampMs") or 0) / 1000.0
    except (TypeError, ValueError):
        expires_at = 0.0
    return {"token": token, "clientId": str(client_id), "expiresAt": expires_at}


def fetch_embed_page(kind: str, sid: str) -> tuple[dict, dict]:
    url = f"https://open.spotify.com/embed/{kind}/{sid}"
    try:
        _, _, body = http_get(url, timeout=20, max_bytes=8_000_000)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ApiError("Spotify could not find that link (404). Is it public?", 404)
        raise ApiError(f"Spotify returned an error ({exc.code}). Try again in a moment.", 502)
    except Exception as exc:  # network error / timeout
        raise ApiError(f"Could not reach Spotify: {exc}", 502)

    html = body.decode("utf-8", "replace")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    if not match:
        raise ApiError("Could not read metadata from Spotify for that link.", 502)
    try:
        payload = json.loads(match.group(1))
        entity = payload["props"]["pageProps"]["state"]["data"]["entity"]
    except Exception:
        raise ApiError("Spotify returned no usable data for that link (it may be private or region-locked).", 404)
    if not isinstance(entity, dict) or not entity.get("name"):
        raise ApiError("Spotify returned no usable data for that link.", 404)
    return entity, _extract_embed_session(payload)


def fetch_embed_entity(kind: str, sid: str) -> dict:
    entity, _ = fetch_embed_page(kind, sid)
    return entity


def resolve_spotify(raw_url: str) -> dict:
    """Resolve a Spotify URL/URI into a normalized collection of tracks."""
    text = str(raw_url or "").strip()
    if not text:
        raise ApiError("Paste a Spotify link first.")
    if len(text) > 4000:
        raise ApiError("That input is too long to be a Spotify link.")

    match = SPOTIFY_RE.search(text)
    if not match:
        # Follow short share links (spotify.link/..., spoti.fi/...)
        short = re.search(
            r"https?://(?:www\.)?(?:spotify\.link|spoti\.fi)/[A-Za-z0-9_-]+", text
        )
        if not short:
            bare = re.search(
                r"(?:^|\s)((?:www\.)?(?:spotify\.link|spoti\.fi)/[A-Za-z0-9_-]+)", text
            )
            short_url = "https://" + bare.group(1) if bare else ""
        else:
            short_url = short.group(0)
        if short_url:
            try:
                final_url, _, _ = http_get(short_url, timeout=20, max_bytes=1_500_000)
            except Exception as exc:
                raise ApiError(f"Could not expand that short Spotify link: {exc}", 502)
            match = SPOTIFY_RE.search(final_url)
    if not match and re.match(r"^(?:www\.)?open\.spotify\.com/", text):
        match = SPOTIFY_RE.search("https://" + text)

    if not match:
        raise ApiError(
            "That doesn't look like a Spotify track, album, playlist, or artist link. "
            "Copy the link from Spotify's Share menu and paste it here."
        )

    kind = match.group(1).lower()
    sid = match.group(2)
    if kind == "playlist":
        return resolve_playlist_page(sid, 1)
    entity = fetch_embed_entity(kind, sid)
    if kind == "track":
        return normalize_track_page(entity, sid)
    return normalize_collection(entity, kind, sid)


def normalize_track_item(item: dict, index: int, album: str, fallback_cover: str) -> dict | None:
    uri = str(item.get("uri") or "")
    uri_match = re.search(r"spotify:track:([A-Za-z0-9]{10,40})", uri)
    if not uri_match:
        return None
    title = clean_text(item.get("title") or item.get("name"), 300) or "Unknown title"
    artists = clean_text(item.get("subtitle"), 300)
    if not artists:
        artists = ", ".join(
            clean_text(a.get("name"), 100)
            for a in (item.get("artists") or [])
            if isinstance(a, dict) and a.get("name")
        ) or "Unknown artist"
    try:
        duration_ms = int(item.get("duration") or 0)
    except (TypeError, ValueError):
        duration_ms = 0
    preview = (item.get("audioPreview") or {}).get("url") or ""
    if not valid_preview_url(preview):
        preview = ""
    return {
        "id": uri_match.group(1),
        "title": title,
        "artists": artists,
        "album": album,
        "durationMs": max(0, duration_ms),
        "preview": preview,
        "previewKnown": True,
        "cover": fallback_cover,
        "trackNumber": index,
    }


def normalize_track_page(entity: dict, sid: str) -> dict:
    cover = entity_cover(entity)
    artists = ", ".join(
        clean_text(a.get("name"), 100)
        for a in (entity.get("artists") or [])
        if isinstance(a, dict) and a.get("name")
    ) or "Unknown artist"
    title = clean_text(entity.get("name"), 300) or "Unknown title"
    try:
        duration_ms = int(entity.get("duration") or 0)
    except (TypeError, ValueError):
        duration_ms = 0
    preview = (entity.get("audioPreview") or {}).get("url") or ""
    if not valid_preview_url(preview):
        preview = ""
    entity_id = entity.get("id") if re.fullmatch(r"[A-Za-z0-9]{10,40}", str(entity.get("id") or "")) else sid
    track = {
        "id": entity_id,
        "title": title,
        "artists": artists,
        "album": "",
        "durationMs": max(0, duration_ms),
        "preview": preview,
        "previewKnown": True,
        "cover": cover,
        "trackNumber": 1,
    }
    return {
        "type": "track",
        "id": entity_id,
        "name": title,
        "artist": artists,
        "cover": cover,
        "trackCount": 1,
        "totalTracks": 1,
        "page": 1,
        "pageSize": PAGE_SIZE,
        "totalPages": 1,
        "hasPrev": False,
        "hasNext": False,
        "partial": False,
        "durationMs": track["durationMs"],
        "tracks": [track],
    }


def normalize_collection(entity: dict, kind: str, sid: str) -> dict:
    name = clean_text(entity.get("name") or entity.get("title"), 300) or "Untitled"
    artist = clean_text(entity.get("subtitle"), 300)
    cover = entity_cover(entity)
    album_name = name if kind == "album" else ""
    tracks = []
    for raw in entity.get("trackList") or []:
        if not isinstance(raw, dict):
            continue
        track = normalize_track_item(raw, len(tracks) + 1, album_name, cover)
        if track:
            tracks.append(track)
    if not tracks:
        raise ApiError("That link didn't contain any playable tracks.", 404)
    found = len(tracks)
    tracks = tracks[:MAX_TRACKS_PER_JOB]
    return {
        "type": kind,
        "id": sid,
        "name": name,
        "artist": artist or ("Spotify" if kind == "playlist" else ""),
        "cover": cover,
        "trackCount": len(tracks),
        "totalTracks": len(tracks),
        "page": 1,
        "pageSize": PAGE_SIZE,
        "totalPages": 1,
        "hasPrev": False,
        "hasNext": False,
        "partial": found > len(tracks),
        "durationMs": sum(t["durationMs"] for t in tracks),
        "tracks": tracks,
    }


# --------------------------------------------------------------------------- #
# Full playlist pagination (Spotify's embed stops at 100 tracks)
# --------------------------------------------------------------------------- #

_B62_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_PLAYLIST_LOCK = threading.RLock()
_PLAYLIST_STATE: dict[str, dict] = {}
_META_LOCK = threading.RLock()


class _TokenExpired(Exception):
    pass


def spotify_id_to_gid(sid: str) -> str:
    """Convert a 22-char base62 Spotify id into its 32-char hex GID."""
    if not re.fullmatch(r"[A-Za-z0-9]{22}", sid or ""):
        raise ValueError("not a 22-character Spotify id")
    value = 0
    for ch in sid:
        value = value * 62 + _B62_ALPHABET.index(ch)
    return format(value, "032x")


def _track_meta_path(tid: str) -> Path:
    return TRACK_META_DIR / f"{tid}.json"


def read_track_meta(tid: str) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9]{10,40}", tid or ""):
        return None
    try:
        data = json.loads(_track_meta_path(tid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("id") == tid:
        return data
    return None


def _merge_write_track_meta(tid: str, updates: dict) -> dict:
    with _META_LOCK:
        cur = read_track_meta(tid) or {"id": tid}
        cur.update(updates)
        cur["id"] = tid
        cur["ts"] = time.time()
        try:
            TRACK_META_DIR.mkdir(parents=True, exist_ok=True)
            tmp = TRACK_META_DIR / f"{tid}.{uuid.uuid4().hex[:8]}.tmp"
            tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, _track_meta_path(tid))
        except OSError as exc:
            log(f"could not cache track metadata for {tid}: {exc}")
        return cur


def _best_meta_cover(data: dict, fallback: str) -> str:
    album = data.get("album") or {}
    group = album.get("cover_group") or album.get("coverGroup") or {}
    best, best_w = "", -1
    for img in group.get("image") or []:
        if not isinstance(img, dict):
            continue
        fid = img.get("file_id") or img.get("fileId") or ""
        if not fid:
            continue
        url = f"https://i.scdn.co/image/{fid}"
        if not valid_cover_url(url):
            continue
        try:
            width = int(img.get("width") or 0)
        except (TypeError, ValueError):
            width = 0
        if width > best_w:
            best, best_w = url, width
    return best or fallback


def _track_from_cached_meta(meta: dict, fallback_cover: str, number: int = 0) -> dict:
    preview_checked = bool(meta.get("previewChecked"))
    preview = meta.get("preview") or ""
    return {
        "id": meta["id"],
        "title": clean_text(meta.get("title"), 300) or "Unknown title",
        "artists": clean_text(meta.get("artists"), 300) or "Unknown artist",
        "album": clean_text(meta.get("album"), 200),
        "durationMs": max(0, int(meta.get("durationMs") or 0)),
        "preview": preview if valid_preview_url(preview) else "",
        "previewKnown": preview_checked,
        "cover": meta.get("cover") if valid_cover_url(meta.get("cover")) else fallback_cover,
        "trackNumber": number,
    }


def _spclient_headers(session: dict) -> dict:
    return {
        "Authorization": "Bearer " + str(session.get("token") or ""),
        "client-id": str(session.get("clientId") or ""),
        "app-platform": "WebPlayer",
        "Accept": "application/json",
    }


def fetch_playlist_track_ids(sid: str, session: dict) -> list[str]:
    """Ask Spotify's internal playlist service for every track id in order."""
    if not session or not session.get("token"):
        raise _TokenExpired()
    url = f"https://spclient.wg.spotify.com/playlist/v2/playlist/{sid}?format=json"
    _, _, body = http_get(
        url, timeout=20, max_bytes=12_000_000, headers=_spclient_headers(session)
    )
    data = json.loads(body)
    items = (data.get("contents") or {}).get("items") or []
    ids: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        m = re.fullmatch(
            r"spotify:track:([A-Za-z0-9]{10,40})", str(item.get("uri") or "")
        )
        if m:
            ids.append(m.group(1))
    if not ids:
        raise ValueError("playlist service returned no tracks")
    return ids


def fetch_spclient_track_meta(tid: str, session: dict, fallback_cover: str) -> dict:
    cached = read_track_meta(tid)
    if (
        cached
        and cached.get("title")
        and time.time() - float(cached.get("ts") or 0) < TRACK_META_TTL
    ):
        return _track_from_cached_meta(cached, fallback_cover)
    if not session or not session.get("token"):
        raise _TokenExpired()
    gid = spotify_id_to_gid(tid)
    url = f"https://spclient.wg.spotify.com/metadata/4/track/{gid}?market=from_token"
    try:
        _, _, body = http_get(
            url, timeout=15, max_bytes=1_500_000, headers=_spclient_headers(session)
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise _TokenExpired()
        raise
    data = json.loads(body)
    artists = ", ".join(
        clean_text(a.get("name"), 100)
        for a in (data.get("artist") or [])
        if isinstance(a, dict) and a.get("name")
    ) or "Unknown artist"
    try:
        duration_ms = max(0, int(data.get("duration") or 0))
    except (TypeError, ValueError):
        duration_ms = 0
    meta = {
        "title": clean_text(data.get("name"), 300) or "Unknown title",
        "artists": artists,
        "album": clean_text((data.get("album") or {}).get("name"), 200),
        "durationMs": duration_ms,
        "cover": _best_meta_cover(data, fallback_cover),
    }
    merged = _merge_write_track_meta(tid, meta)
    return _track_from_cached_meta(merged, fallback_cover)


def fetch_track_preview(tid: str) -> str:
    """Look up a 30s preview URL from the public track embed (cached on disk)."""
    cached = read_track_meta(tid)
    if cached and cached.get("previewChecked"):
        preview = cached.get("preview") or ""
        return preview if valid_preview_url(preview) else ""
    try:
        _, _, body = http_get(
            f"https://open.spotify.com/embed/track/{tid}", timeout=15, max_bytes=2_500_000
        )
    except Exception as exc:
        raise ApiError("Could not reach Spotify to load that preview. Try again.", 502)
    html = body.decode("utf-8", "replace")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S
    )
    preview = ""
    if match:
        try:
            payload = json.loads(match.group(1))
            entity = payload["props"]["pageProps"]["state"]["data"]["entity"]
            candidate = (entity.get("audioPreview") or {}).get("url") or ""
            if valid_preview_url(candidate):
                preview = candidate
        except Exception:
            preview = ""
    _merge_write_track_meta(tid, {"preview": preview, "previewChecked": True})
    return preview


def load_playlist_state(sid: str, refresh: bool = False) -> dict:
    now = time.time()
    with _PLAYLIST_LOCK:
        cached = _PLAYLIST_STATE.get(sid)
        if not refresh and cached and now - cached["ts"] < PLAYLIST_STATE_TTL:
            return cached

    entity, session = fetch_embed_page("playlist", sid)
    name = clean_text(entity.get("name") or entity.get("title"), 300) or "Untitled"
    artist = clean_text(entity.get("subtitle"), 300) or "Spotify"
    cover = entity_cover(entity)

    embed_map: dict[str, dict] = {}
    embed_order: list[str] = []
    for raw in entity.get("trackList") or []:
        if not isinstance(raw, dict):
            continue
        item = normalize_track_item(raw, len(embed_order) + 1, "", cover)
        if item:
            embed_map[item["id"]] = item
            embed_order.append(item["id"])

    ids: list[str] | None = None
    partial = False
    try:
        ids = fetch_playlist_track_ids(sid, session)
    except Exception as exc:
        log(f"playlist {sid}: full track list unavailable ({exc}); using embed tracks")
    if not ids:
        ids = list(embed_order)
        partial = len(embed_order) >= PAGE_SIZE
    if not ids:
        raise ApiError("That link didn't contain any playable tracks.", 404)

    state = {
        "ts": now,
        "id": sid,
        "name": name,
        "artist": artist,
        "cover": cover,
        "embed_map": embed_map,
        "ids": ids,
        "session": session,
        "partial": partial,
    }
    with _PLAYLIST_LOCK:
        _PLAYLIST_STATE[sid] = state
    return state


def _refresh_playlist_session(state: dict) -> dict:
    _, session = fetch_embed_page("playlist", state["id"])
    with _PLAYLIST_LOCK:
        state["session"] = session
    return session


def build_playlist_page(state: dict, page: int) -> dict:
    ids = state["ids"]
    total = len(ids)
    if total == 0:
        raise ApiError("That link didn't contain any playable tracks.", 404)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    if page < 1 or page > total_pages:
        raise ApiError(
            f"Page {page} doesn't exist — this playlist has {total_pages} "
            f"page{'s' if total_pages != 1 else ''}.",
            404,
        )
    start = (page - 1) * PAGE_SIZE
    end = min(total, start + PAGE_SIZE)
    page_ids = ids[start:end]
    tracks: list[dict | None] = [None] * len(page_ids)
    need: list[int] = []
    for j, tid in enumerate(page_ids):
        embedded = state["embed_map"].get(tid)
        if embedded:
            track = dict(embedded)
            track["trackNumber"] = start + j + 1
            track["previewKnown"] = True
            tracks[j] = track
        else:
            need.append(j)

    def collect(indices: list[int], session: dict):
        results: dict[int, dict] = {}
        expired: list[int] = []
        if not indices:
            return results, expired
        workers = min(10, len(indices))
        with ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="playlist-meta"
        ) as pool:
            futures = {
                pool.submit(
                    fetch_spclient_track_meta, page_ids[j], session, state["cover"]
                ): j
                for j in indices
            }
            for fut in as_completed(futures):
                j = futures[fut]
                try:
                    results[j] = fut.result()
                except _TokenExpired:
                    expired.append(j)
                except Exception as exc:
                    log(f"track metadata failed for {page_ids[j]}: {exc}")
        return results, expired

    if need:
        results, expired = collect(need, state["session"])
        if expired:
            try:
                session = _refresh_playlist_session(state)
                retried, _ = collect(expired, session)
                results.update(retried)
            except Exception as exc:
                log(f"playlist {state['id']}: session refresh failed: {exc}")
        for j, track in results.items():
            track = dict(track)
            track["trackNumber"] = start + j + 1
            tracks[j] = track

    final_tracks = [t for t in tracks if t]
    if not final_tracks:
        raise ApiError("Could not load that playlist page. Try again in a moment.", 502)

    return {
        "type": "playlist",
        "id": state["id"],
        "name": state["name"],
        "artist": state["artist"] or "Spotify",
        "cover": state["cover"],
        "trackCount": total,
        "totalTracks": total,
        "page": page,
        "pageSize": PAGE_SIZE,
        "totalPages": total_pages,
        "hasPrev": page > 1,
        "hasNext": page < total_pages,
        "partial": bool(state.get("partial")),
        "durationMs": sum(t.get("durationMs") or 0 for t in final_tracks),
        "tracks": final_tracks,
    }


def resolve_playlist_page(sid: str, page: int = 1) -> dict:
    state = load_playlist_state(sid)
    return build_playlist_page(state, page)


def sanitize_track(raw, index: int = 0) -> dict:
    if not isinstance(raw, dict):
        raise ApiError("Invalid track data.")
    tid = str(raw.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9]{6,40}", tid):
        raise ApiError("Invalid track id.")
    try:
        duration_ms = int(raw.get("durationMs") or 0)
    except (TypeError, ValueError):
        duration_ms = 0
    cover = raw.get("cover") if valid_cover_url(raw.get("cover")) else ""
    preview = raw.get("preview") if valid_preview_url(raw.get("preview")) else ""
    return {
        "id": tid,
        "title": clean_text(raw.get("title"), 300) or "Unknown title",
        "artists": clean_text(raw.get("artists"), 300) or "Unknown artist",
        "album": clean_text(raw.get("album"), 200),
        "durationMs": max(0, min(duration_ms, 24 * 3600 * 1000)),
        "cover": cover,
        "preview": preview,
        "trackNumber": index + 1,
    }


# --------------------------------------------------------------------------- #
# YouTube search + download + ffmpeg conversion
# --------------------------------------------------------------------------- #


class TrackError(Exception):
    pass


def _find_js_runtime() -> tuple[str, list[str]]:
    """Return (directory to prepend to PATH, extra yt-dlp args) for a JS runtime.

    yt-dlp 2026.x uses a JavaScript runtime (Node or Deno) to solve YouTube's
    player challenges. On Windows the portable EXE bundles node.exe so the
    friend's PC does not need anything pre-installed.
    """
    candidates: list[tuple[str, str]] = []
    exe_suffix = ".exe" if IS_WINDOWS else ""
    # Bundled runtimes first: portable Windows EXE / Linux tarball place node
    # (or deno) next to the app or in its bin/ folder.
    for base in (BUNDLE_DIR, EXE_DIR):
        for directory in (base, base / "bin"):
            for kind in ("node", "deno"):
                candidate = directory / f"{kind}{exe_suffix}"
                if candidate.is_file():
                    candidates.append((kind, str(candidate)))
    if IS_WINDOWS:
        for kind, names in (("node", ("node.exe", "node")), ("deno", ("deno.exe", "deno"))):
            for name in names:
                found = shutil.which(name)
                if found:
                    candidates.append((kind, found))
                    break
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(env_key)
            if not root:
                continue
            for kind, parts in (
                ("node", ("nodejs", "node.exe")),
                ("deno", ("Deno", "deno.exe")),
            ):
                candidate = Path(root).joinpath(*parts)
                if candidate.is_file():
                    candidates.append((kind, str(candidate)))
    else:
        node = shutil.which("node")
        if not node:
            path_candidates = [
                Path.home() / ".local" / "bin" / "node",
                Path("/usr/local/bin/node"),
                Path("/usr/bin/node"),
            ]
            mise_root = Path.home() / ".local" / "share" / "mise" / "installs" / "node"
            if mise_root.is_dir():
                path_candidates = sorted(mise_root.glob("*/bin/node"), reverse=True) + path_candidates
            for candidate in path_candidates:
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    node = str(candidate)
                    break
        if node:
            candidates.append(("node", node))
        deno = shutil.which("deno")
        if deno:
            candidates.append(("deno", deno))

    seen: set[str] = set()
    for kind, path in candidates:
        if path in seen or not Path(path).is_file():
            continue
        seen.add(path)
        return str(Path(path).parent), ["--js-runtimes", f"{kind}:{path}"]
    return "", []


_JS_RUNTIME_DIR, JS_RUNTIME_ARGS = _find_js_runtime()
SUBPROC_ENV = os.environ.copy()
if IS_FROZEN:
    # Do not leak PyInstaller's onefile bookkeeping into the helper tools.
    # yt-dlp.exe is itself a PyInstaller bundle; inheriting our _MEI home dir
    # or parent-process marker makes its bootloader try to reuse our bundle
    # and fail its security validation instead of unpacking normally.
    for _pyi_var in (
        "_PYI_APPLICATION_HOME_DIR",
        "_PYI_ARCHIVE_FILE",
        "_PYI_PARENT_PROCESS_LEVEL",
        "_PYI_SPLASH_IPC",
        "_MEIPASS2",
    ):
        SUBPROC_ENV.pop(_pyi_var, None)
SUBPROC_ENV["PYTHONUNBUFFERED"] = "1"
SUBPROC_ENV["PYTHONIOENCODING"] = "utf-8"
SUBPROC_ENV["PYTHONUTF8"] = "1"
_EXTRA_PATH_DIRS: list[str] = []
if _JS_RUNTIME_DIR:
    _EXTRA_PATH_DIRS.append(_JS_RUNTIME_DIR)
if IS_FROZEN:
    for directory in (str(BUNDLE_DIR), str(EXE_DIR)):
        if directory not in _EXTRA_PATH_DIRS:
            _EXTRA_PATH_DIRS.append(directory)
if _EXTRA_PATH_DIRS:
    SUBPROC_ENV["PATH"] = os.pathsep.join(_EXTRA_PATH_DIRS + [SUBPROC_ENV.get("PATH", "")])

# Hide the transient yt-dlp/ffmpeg console windows on Windows.
SUBPROC_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

# Arabic-script letter forms that spell the same word but survive NFKD
# normalization (hamza seats are already split by NFKD).
_ARABIC_SCRIPT_FOLDS = str.maketrans(
    {
        "\u0671": "\u0627",
        "\u0649": "\u064a",
        "\u06cc": "\u064a",
        "\u06d2": "\u064a",
        "\u0629": "\u0647",
        "\u06c0": "\u0647",
        "\u06c1": "\u0647",
        "\u06a9": "\u0643",
        "\u0640": None,
    }
)

# Markers that identify a different recording of the same song (cover, live
# take, sped-up edit, etc.). They only count against a candidate when the
# Spotify title/artist does not carry the same marker itself.
_OTHER_CUT_WORDS = (
    "instrumental|inst|karaoke|off vocal|acapella|a cappella|cover|remix|mashup|"
    "live|ao vivo|en vivo|en directo|concert|acoustic|acustic[oa]|unplugged|piano|"
    "sped up|speed up|slowed|nightcore|reverb|8d|\\d+d audio|bass ?boosted|reaction|tutorial|"
    "(?:chinese|english|japanese|korean|spanish) ver(?:sion)?"
)
_OTHER_CUT_RE = re.compile(rf"(?<!\w)(?:{_OTHER_CUT_WORDS})(?!\w)")
_OTHER_CUT_ALIASES = {
    "inst": "instrumental",
    "a cappella": "acapella",
    "ao vivo": "live",
    "en vivo": "live",
    "en directo": "live",
    "acustico": "acoustic",
    "acustica": "acoustic",
    "speed up": "sped up",
}

# Max Spotify-vs-YouTube length gap for the title+duration check: right title
# but >30s off means a remix/live/extended cut, so reject it rather than ship
# the wrong recording under the right metadata.
_DURATION_TOLERANCE_S = 7.0
_DURATION_TOLERANCE_S_WIDE = 30.0


def _normalize_title(value: str | None) -> str:
    """Lowercase, fold diacritics, drop bracketed asides and feat. tails.

    Keeps letters/digits/marks from any script, so non-Latin titles compare
    correctly. Does NOT split on " - " because YouTube titles commonly use
    "Artist - Song"; Spotify-side variant suffixes are stripped separately.
    """
    if not value:
        return ""
    text = str(value).translate(_ARABIC_SCRIPT_FOLDS)
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )
    text = "".join(
        str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in text
    )
    text = text.lower()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = re.sub(r"\b(feat\.?|ft\.?)\s+.*$", "", text, flags=re.IGNORECASE)
    text = text.replace("'", "").replace("\u2019", "")
    text = "".join(
        ch if (ch.isspace() or unicodedata.category(ch)[0] in "LNM") else " " for ch in text
    )
    return re.sub(r"\s+", " ", text).strip()


def _spotify_title_core(value: str | None) -> str:
    """Drop the " - Variant" suffix Spotify adds to differentiate releases."""
    if not value:
        return ""
    return str(value).split(" - ", 1)[0]


def _other_cut_words(text: str | None) -> set[str]:
    """Other-cut markers carried by text, brackets included ("(Inst.)" -> {"inst"})."""
    folded = "".join(
        c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)
    ).lower()
    found = _OTHER_CUT_RE.findall(re.sub(r"[\W_]+", " ", folded))
    return {_OTHER_CUT_ALIASES.get(word, word) for word in found}


def _names_other_cut(
    yt_title: str | None, expected_title: str | None, expected_artists: str | None
) -> bool:
    """True when the upload is a cover/live/instrumental/sped-up cut the track did not ask for."""
    own = _other_cut_words(f"{expected_title or ''} {expected_artists or ''}")
    return bool(_other_cut_words(yt_title) - own)


def _artist_tokens(artists: str | None) -> list[str]:
    raw_tokens = re.split(
        r"[,&]+|\s+(?:feat\.?|ft\.?)\s+", str(artists or ""), flags=re.IGNORECASE
    )
    tokens = [_normalize_title(token) for token in raw_tokens]
    return [token for token in tokens if token]


def _channel_is_artist(entry: dict, artist_tokens: list[str]) -> bool:
    """True when the upload channel belongs to the artist.

    Whole names only: the channel's words must contain the artist's words in
    order, or equal them with the spaces dropped ("johnlennon", "TheWeekndVEVO").
    """
    words = _normalize_title(entry.get("channel") or entry.get("uploader")).split()
    squeezed = "".join(words).removesuffix("vevo")
    for artist in artist_tokens:
        name = artist.split()
        if not name:
            continue
        if any(words[i : i + len(name)] == name for i in range(len(words) - len(name) + 1)):
            return True
        if "".join(name) == squeezed:
            return True
    return False


def _title_plausibly_matches(yt_title: str | None, expected_title: str | None) -> bool:
    """True when the candidate title could reasonably be the Spotify track."""
    if not yt_title or not expected_title:
        return False
    core = _spotify_title_core(expected_title)
    target = _normalize_title(core)
    yt = yt_title
    if not target:
        # Titles that are entirely bracketed, e.g. "(sic)": unbracket only at
        # the start or after a separator, and match a whole title part.
        yt, core = (
            re.sub(r"(^|[-\u2013\u2014:|])\s*[(\[]([^)\]]*)[)\]]", r"\1 \2 ", text or "")
            for text in (yt_title, core)
        )
        target = _normalize_title(core)
        sep = r"(?:\s[-\u2013\u2014:|]|[-\u2013\u2014:|]\s)(?![^(\[]*[)\]])"
        parts = re.split(sep, yt or "")
        return bool(target) and target in map(_normalize_title, parts)
    norm_yt = _normalize_title(yt)
    if not norm_yt:
        return False
    if len(target) >= 4:
        return target in norm_yt
    # Short titles ("I", "Up") need a whole-word match.
    return target in norm_yt.split()


def _is_bot_check(reason: str) -> bool:
    text = (reason or "").lower()
    return (
        "not a bot" in text
        or "captcha challenge" in text
        or ("sign in to confirm" in text and "your age" not in text)
    )


def _is_rate_limit(reason: str) -> bool:
    text = (reason or "").lower().replace("\u2019", "'")
    return "rate-limited by youtube" in text or "isn't available, try again later" in text


_GONE_MARKERS = (
    "unavailable",
    "not available",
    "isn't available",
    "in your country",
    "private video",
    "removed",
    "members-only",
    "confirm your age",
)


def _upload_is_gone(reason: str) -> bool:
    text = (reason or "").lower().replace("\u2019", "'")
    if _is_rate_limit(text) or _is_bot_check(text):
        return False
    return any(marker in text for marker in _GONE_MARKERS)


def search_youtube(query: str, count: int = 8) -> list[dict]:
    # Direct URL sources (e.g. YouTube Music search pages) are passed through.
    # Plain text queries use ytsearchN:.
    if query.startswith(("http://", "https://", "ytmusic:", "ytsearch:")):
        source = query
    else:
        source = f"ytsearch{count}:{query}"
    cmd = [
        YTDLP_BIN,
        *JS_RUNTIME_ARGS,
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--no-color",
        source,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            env=SUBPROC_ENV,
            creationflags=SUBPROC_FLAGS,
        )
    except subprocess.TimeoutExpired:
        raise TrackError("YouTube search timed out. Please try again.")
    if not proc.stdout.strip():
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["unknown error"]
        raise TrackError(f"YouTube search failed: {tail[0][:200]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise TrackError("YouTube search returned unreadable data.")
    entries = data.get("entries") or []
    results: list[dict] = []
    for e in entries:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        # YouTube Music search pages can include channels/playlists; keep actual videos.
        if e.get("_type") == "url" and e.get("ie_key") and e.get("ie_key") != "Youtube":
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", str(e.get("id") or "")):
            continue
        results.append(e)
    return results


def _simplify_search(query: str) -> str:
    """Strip parenthetical/bracketed qualifiers for a looser fallback search."""
    stripped = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", query)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    return stripped


def build_search_queries(track: dict) -> list[str]:
    """Build the ordered list of searches to try for a track.

    The first search asks for the exact title + artists + "audio"; later ones
    broaden it by stripping bracketed qualifiers and the "audio" hint.
    """
    title = clean_text(track.get("title"), 200)
    artists = clean_text(track.get("artists"), 200)
    primary = f"{title} {artists} audio".strip()
    queries = [primary]
    for query in (
        _simplify_search(primary),
        primary.removesuffix(" audio").strip(),
        f"{_spotify_title_core(title)} {artists} audio".strip(),
    ):
        if query and query not in queries:
            queries.append(query)
    return queries


def select_candidates(
    candidates: list[dict], track: dict, exclude: set[str] | None = None
) -> list[dict]:
    """Return only uploads that can confidently be the requested recording.

    Selection rules (strict by design - failing beats saving the wrong song):
      1. The YouTube title must plausibly contain the Spotify track title and
         must not name another cut of it (cover, live, instrumental, sped up,
         remix, etc.) unless the Spotify title/artists ask for that cut.
      2. An artist must appear in the title or be the upload channel (skipped
         for artists with no Latin characters, which YouTube often romanizes).
      3. With a known duration, candidates are ordered by how close they are
         to the Spotify duration; if even the closest is >30s off, no match.
    """
    excluded = exclude or set()
    expected_title = track.get("title") or ""
    expected_artists = track.get("artists") or ""
    expected_duration_s = (track.get("durationMs") or 0) / 1000.0 or None

    entries = [c for c in candidates if c.get("id") and c["id"] not in excluded]
    if not entries:
        return []

    title_ok = [
        c
        for c in entries
        if _title_plausibly_matches(c.get("title"), expected_title)
        and not _names_other_cut(c.get("title"), expected_title, expected_artists)
    ]
    if not title_ok:
        return []

    pool = title_ok
    artist_tokens = _artist_tokens(expected_artists)
    if artist_tokens:
        pool = [
            c
            for c in title_ok
            if any(
                artist in _normalize_title(c.get("title") or "")
                for artist in artist_tokens
            )
            or _channel_is_artist(c, artist_tokens)
        ]
        if not pool and not any(re.search(r"[a-z0-9]", token) for token in artist_tokens):
            # All-non-Latin artist names are often romanized on YouTube, so a
            # title+artist gate would reject every upload; fall back to title.
            pool = title_ok
        if not pool:
            return []

    if expected_duration_s:
        timed = [c for c in pool if c.get("duration")]
        if timed:
            timed.sort(key=lambda c: abs(float(c["duration"]) - expected_duration_s))
            if abs(float(timed[0]["duration"]) - expected_duration_s) > _DURATION_TOLERANCE_S_WIDE:
                return []
            return timed
        if len(pool) > 1:
            # No durations on any candidate: keep YouTube's own ordering.
            return pool
    return pool


# Alternate YouTube player clients for a second try when the default clients
# are bot-challenged or refused. YouTube blocks clients one at a time.
_RETRY_PLAYER_CLIENTS = "android,ios,tv,web_safari"


def _clear_source_files(outdir: Path) -> None:
    for leftover in outdir.glob("source.*"):
        try:
            leftover.unlink()
        except OSError:
            pass


def _run_ytdlp_download(video_id: str, outdir: Path, extra_args: list[str], progress_cb) -> None:
    outtmpl = str(outdir / "source.%(ext)s")
    cmd = [
        YTDLP_BIN,
        *JS_RUNTIME_ARGS,
        "--no-playlist",
        "--no-warnings",
        "--no-color",
        "--newline",
        "--retries",
        "5",
        "--socket-timeout",
        "15",
        *extra_args,
        "-f",
        "bestaudio/best",
        "-o",
        outtmpl,
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=SUBPROC_ENV,
        creationflags=SUBPROC_FLAGS,
    )

    def _kill():
        if proc.poll() is None:
            proc.kill()

    watchdog = threading.Timer(300, _kill)
    watchdog.start()
    errors: list[str] = []
    try:
        for line in proc.stdout:
            line = line.rstrip()
            match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
            if match and progress_cb:
                try:
                    progress_cb(float(match.group(1)))
                except Exception:
                    pass
            elif line.startswith("ERROR:"):
                errors.append(line)
        rc = proc.wait()
    finally:
        watchdog.cancel()
    if rc != 0:
        raise TrackError(
            "yt-dlp could not download the audio"
            + (f": {errors[-1][:300]}" if errors else ".")
        )
    files = [
        p for p in outdir.glob("source.*") if not p.name.endswith((".part", ".ytdl"))
    ]
    if not files:
        raise TrackError("yt-dlp finished but produced no audio file.")


def download_video(video_id: str, outdir: Path, progress_cb=None) -> None:
    """Download one YouTube video's audio, retrying with alternate clients."""
    attempts = [
        [],
        ["--extractor-args", f"youtube:player_client={_RETRY_PLAYER_CLIENTS}"],
    ]
    last_error: TrackError | None = None
    for index, extra_args in enumerate(attempts):
        if index:
            _clear_source_files(outdir)
            log(f"  retrying {video_id} with alternate YouTube clients")
        try:
            _run_ytdlp_download(video_id, outdir, extra_args, progress_cb)
            return
        except TrackError as exc:
            last_error = exc
            reason = str(exc)
            # Another player client can get past a bot-challenge or client
            # refusal, but not a removed/region-blocked video or a rate limit.
            if index == 0 and (_upload_is_gone(reason) or _is_rate_limit(reason)):
                break
    if last_error:
        raise last_error
    raise TrackError("yt-dlp could not download the audio.")


def download_cover(url: str, dest_stem: Path) -> Path | None:
    if not valid_cover_url(url):
        return None
    try:
        _, _, data = http_get(url, timeout=15, max_bytes=10_000_000)
    except Exception:
        return None
    if len(data) < 100:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        suffix = ".png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        suffix = ".webp"
    else:
        suffix = ".jpg"
    out = dest_stem.with_suffix(suffix)
    out.write_bytes(data)
    return out


def convert_to_mp3(src: Path, dest: Path, track: dict, cover: Path | None) -> None:
    title = track.get("title") or "Unknown title"
    artist = track.get("artists") or "Unknown artist"
    album = track.get("album") or "Single"
    track_no = str(track.get("trackNumber") or 1)

    cmd = [FFMPEG_BIN, "-y", "-loglevel", "error", "-i", str(src)]
    if cover:
        cmd += ["-i", str(cover)]
    cmd += ["-map", "0:a:0"]
    if cover:
        cmd += ["-map", "1:v:0"]
    cmd += [
        "-map_metadata", "-1",
        "-c:a", "libmp3lame",
        "-b:a", "320k",
        "-ar", "44100",
        "-ac", "2",
    ]
    if cover:
        if cover.suffix.lower() == ".jpg":
            cmd += ["-c:v", "copy"]
        else:
            cmd += ["-c:v", "mjpeg", "-q:v", "2"]
        cmd += ["-disposition:v:0", "attached_pic"]
    cmd += [
        "-id3v2_version", "3",
        "-metadata", f"title={title}",
        "-metadata", f"artist={artist}",
        "-metadata", f"album={album}",
        "-metadata", f"track={track_no}",
    ]
    if cover:
        cmd += [
            "-metadata:s:v", "title=Album cover",
            "-metadata:s:v", "comment=Cover (front)",
        ]
    cmd += ["-f", "mp3", str(dest)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            env=SUBPROC_ENV,
            creationflags=SUBPROC_FLAGS,
        )
    except subprocess.TimeoutExpired:
        raise TrackError("ffmpeg timed out while converting the audio.")
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1024:
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["unknown ffmpeg error"]
        raise TrackError(f"ffmpeg failed to convert the audio: {tail[0][:160]}")


_track_locks_guard = threading.Lock()
_track_locks: dict[str, threading.Lock] = {}


def _track_lock(track_id: str) -> threading.Lock:
    with _track_locks_guard:
        return _track_locks.setdefault(track_id, threading.Lock())


def track_filename(track: dict) -> str:
    return f"{safe_filename(track['artists'] + ' - ' + track['title'], 140)}.mp3"


def get_track_mp3(track: dict, on_stage=None) -> Path:
    """Return the cached MP3 path for a track, downloading it if necessary.

    on_stage(stage, progress, message) is called as work progresses.
    """

    def stage(name, progress, message):
        if on_stage:
            try:
                on_stage(name, max(0.0, min(1.0, float(progress))), message)
            except Exception:
                pass

    tid = track["id"]
    cache_path = TRACK_CACHE / f"{tid}.mp3"
    if cache_path.exists() and cache_path.stat().st_size > 20_000:
        stage("done", 1.0, "Loaded from cache")
        return cache_path

    with _track_lock(tid):
        if cache_path.exists() and cache_path.stat().st_size > 20_000:
            stage("done", 1.0, "Loaded from cache")
            return cache_path

        work = TMP_DIR / f"track-{tid}-{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            stage("searching", 0.04, "Searching YouTube for the best match…")
            queries = build_search_queries(track)
            gone: set[str] = set()
            attempted: set[str] = set()
            chosen: dict | None = None
            last_error: TrackError | None = None
            saw_eligible = False
            saw_rejected = False
            rate_limited = False
            searches_succeeded = 0

            for query in queries:
                if attempted and chosen is None:
                    stage("searching", 0.08, "Trying a broader search…")
                try:
                    found = search_youtube(query, 5)
                except TrackError as exc:
                    last_error = exc
                    continue
                searches_succeeded += 1
                eligible = select_candidates(found, track, exclude=gone)
                if found and not eligible:
                    saw_rejected = True
                gone_here = 0
                for cand in eligible:
                    vid = str(cand.get("id") or "")
                    if not vid or vid in attempted:
                        continue
                    attempted.add(vid)
                    saw_eligible = True
                    try:
                        stage("downloading", 0.10, "Downloading audio… 0%")
                        download_video(
                            vid,
                            work,
                            lambda pct: stage(
                                "downloading",
                                0.10 + 0.65 * (pct / 100.0),
                                f"Downloading audio… {int(pct)}%",
                            ),
                        )
                        chosen = cand
                        break
                    except TrackError as exc:
                        last_error = exc
                        reason = str(exc)
                        log(f"  candidate {vid} failed for {tid}: {reason[:200]}")
                        _clear_source_files(work)
                        gone.add(vid)
                        if _is_rate_limit(reason):
                            rate_limited = True
                            break
                        gone_here += 1
                        if gone_here >= 3:
                            break
                if chosen is not None or rate_limited:
                    break

            if chosen is None:
                if rate_limited:
                    raise TrackError(
                        "YouTube has rate-limited downloads right now. Wait a bit and try again."
                    )
                if saw_eligible and last_error is not None:
                    if _is_bot_check(str(last_error)):
                        raise TrackError(
                            "YouTube asked this network to confirm it's not a bot. "
                            "Wait a while and try again."
                        )
                    raise TrackError(
                        "Could not download a matching YouTube result for that track. "
                        f"Last error: {last_error}"
                    )
                if saw_rejected:
                    raise TrackError(
                        "Could not find the original version of that track (only covers/remixes/alternate versions were found). "
                        "Try a different Spotify link or version."
                    )
                if last_error is not None and searches_succeeded == 0:
                    raise TrackError(str(last_error))
                raise TrackError("No matching audio was found on YouTube.")

            sources = [
                p for p in work.glob("source.*") if not p.name.endswith((".part", ".ytdl"))
            ]
            if not sources:
                raise TrackError("No audio file was produced.")
            src = sources[0]

            stage("converting", 0.80, "Converting to 320 kbps MP3 + tags…")
            cover = download_cover(track.get("cover") or "", work / "cover")
            out_mp3 = work / "out.mp3"
            convert_to_mp3(src, out_mp3, track, cover)

            part = TRACK_CACHE / f".{tid}.{uuid.uuid4().hex[:6]}.part"
            shutil.copyfile(out_mp3, part)
            os.replace(part, cache_path)
            log(f"  downloaded {tid}: {chosen.get('title', '')[:70]} [{chosen.get('id')}]")
            stage("done", 1.0, "Ready")
            return cache_path
        finally:
            shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Jobs (single-track downloads and ZIP archives)
# --------------------------------------------------------------------------- #


class Job:
    def __init__(self, kind: str, title: str, total: int = 1):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.total = total
        self.status = "queued"
        self.stage = "queued"
        self.message = "Queued…"
        self.progress = 0.0
        self.done_count = 0
        self.completed_keys: list[str] = []
        self.failed_keys: list[str] = []
        self.active_keys: list[str] = []
        self.errors: list[dict] = []
        self.error: str | None = None
        self.filename: str | None = None
        self.file_path: str | None = None
        self.created_at = time.time()
        self.lock = threading.Lock()

    def update(self, **fields):
        with self.lock:
            for key, value in fields.items():
                setattr(self, key, value)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "id": self.id,
                "kind": self.kind,
                "title": self.title,
                "status": self.status,
                "stage": self.stage,
                "message": self.message,
                "progress": round(self.progress, 4),
                "doneCount": self.done_count,
                "total": self.total,
                "completedKeys": list(self.completed_keys),
                "failedKeys": list(self.failed_keys),
                "activeKeys": list(self.active_keys),
                "errors": list(self.errors),
                "error": self.error,
                "filename": self.filename,
                "fileReady": self.status == "done",
                "createdAt": self.created_at,
            }


JOBS: dict[str, Job] = {}
JOBS_LOCK = threading.Lock()
EXECUTOR = ThreadPoolExecutor(max_workers=6, thread_name_prefix="larrys-songs-job")


def get_job(job_id: str) -> Job | None:
    with JOBS_LOCK:
        return JOBS.get(job_id)


def add_job(job: Job) -> None:
    with JOBS_LOCK:
        JOBS[job.id] = job


def run_track_job(job: Job, track: dict) -> None:
    try:
        job.update(status="running", stage="searching", message="Searching YouTube…", progress=0.03)

        def on_stage(stage, progress, message):
            job.update(stage=stage, progress=progress, message=message)

        path = get_track_mp3(track, on_stage)
        job.update(
            status="done",
            stage="done",
            progress=1.0,
            message="Ready",
            filename=track_filename(track),
            file_path=str(path),
            done_count=1,
            completed_keys=["0"],
            active_keys=[],
        )
    except TrackError as exc:
        job.update(status="error", error=str(exc), message=str(exc), active_keys=[])
    except Exception:
        traceback.print_exc()
        job.update(
            status="error",
            error="Something went wrong while downloading that track.",
            message="Something went wrong.",
            active_keys=[],
        )


def run_zip_job(job: Job, name: str, tracks: list[dict]) -> None:
    try:
        job_dir = JOBS_DIR / job.id
        job_dir.mkdir(parents=True, exist_ok=True)
        total = len(tracks)
        job.update(status="running", stage="downloading", message="Starting download…", progress=0.0)
        results: list[Path | None] = [None] * total
        errors: list[dict] = []

        def work(index: int, track: dict):
            key = str(index)
            with job.lock:
                job.active_keys.append(key)
            try:
                path = get_track_mp3(track)
                return index, path, None
            except TrackError as exc:
                return index, None, str(exc)
            except Exception as exc:  # keep other tracks going
                traceback.print_exc()
                return index, None, f"Unexpected error: {exc}"
            finally:
                with job.lock:
                    if key in job.active_keys:
                        job.active_keys.remove(key)

        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="larrys-songs-zip") as pool:
            futures = [pool.submit(work, i, tr) for i, tr in enumerate(tracks)]
            for fut in as_completed(futures):
                index, path, err = fut.result()
                key = str(index)
                with job.lock:
                    if err:
                        job.failed_keys.append(key)
                        job.errors.append(
                            {"key": key, "title": tracks[index]["title"], "error": err}
                        )
                    else:
                        results[index] = path
                        job.completed_keys.append(key)
                    job.done_count += 1
                    job.progress = job.done_count / max(1, total)
                    job.message = "Downloading tracks…"

        succeeded = sum(1 for p in results if p)
        if succeeded == 0:
            job.update(
                status="error",
                error="All tracks failed to download." if total else "No tracks to download.",
                message="All tracks failed to download.",
                active_keys=[],
            )
            return

        job.update(stage="packaging", message="Packaging ZIP archive…", progress=0.99)
        zip_name = safe_filename(name or "spotify-download", 100) + ".zip"
        zip_path = job_dir / "archive.zip"
        width = max(2, len(str(total)))
        seen_names: dict[str, int] = {}
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
            for index, path in enumerate(results):
                if not path:
                    continue
                track = tracks[index]
                base = safe_filename(
                    f"{index + 1:0{width}d} - {track['artists']} - {track['title']}", 140
                )
                arcname = base + ".mp3"
                count = seen_names.get(arcname, 0) + 1
                seen_names[arcname] = count
                if count > 1:
                    arcname = f"{base} ({count}).mp3"
                zf.write(path, arcname)

        if len(errors) == 0:
            message = "ZIP archive ready"
        else:
            message = f"ZIP ready — {succeeded} of {total} tracks ({len(errors)} failed)"
        job.update(
            status="done",
            stage="done",
            progress=1.0,
            message=message,
            filename=zip_name,
            file_path=str(zip_path),
            active_keys=[],
        )
    except Exception:
        traceback.print_exc()
        job.update(
            status="error",
            error="Something went wrong while building the ZIP archive.",
            message="Something went wrong.",
            active_keys=[],
        )


def cleanup_old_jobs() -> None:
    now = time.time()
    if JOBS_DIR.is_dir():
        for entry in JOBS_DIR.iterdir():
            try:
                if entry.is_dir() and now - entry.stat().st_mtime > JOB_TTL_SECONDS:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                pass
    if TMP_DIR.is_dir():
        for entry in TMP_DIR.iterdir():
            try:
                if entry.is_dir() and now - entry.stat().st_mtime > 6 * 3600:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                pass
    if TRACK_META_DIR.is_dir():
        cutoff = now - 60 * 24 * 3600
        for entry in TRACK_META_DIR.iterdir():
            try:
                if entry.is_file() and entry.suffix == ".json" and entry.stat().st_mtime < cutoff:
                    entry.unlink()
            except OSError:
                pass
    with JOBS_LOCK:
        for job_id, job in list(JOBS.items()):
            if now - job.created_at > JOB_TTL_SECONDS:
                JOBS.pop(job_id, None)


# --------------------------------------------------------------------------- #
# HTTP server
# --------------------------------------------------------------------------- #


def sniff_image_mime(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return "application/octet-stream"


class Handler(BaseHTTPRequestHandler):
    server_version = "LarrysSongs-Local/1.0"
    protocol_version = "HTTP/1.1"

    # ---------- low level helpers ---------- #

    def log_message(self, fmt, *args):  # keep the terminal calm
        if "/api/" in (self.path or "") and "jobs" not in (self.path or ""):
            log(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}")

    def _send(self, status: int, body: bytes, content_type: str, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        extra = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        extra.update(headers or {})
        for key, value in extra.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _serve_file(self, path: Path, content_type: str, download_name: str | None = None):
        if not path.is_file():
            raise ApiError("File is no longer available.", 404)
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download_name:
            ascii_name = safe_filename(download_name, 180)
            quoted = urllib.parse.quote(download_name, safe="")
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}",
            )
        self.end_headers()
        try:
            with open(path, "rb") as fh:
                shutil.copyfileobj(fh, self.wfile, length=64 * 1024)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_static(self, rel: str):
        rel = urllib.parse.unquote(rel)
        if not rel:
            rel = "index.html"
        root = STATIC_DIR.resolve()
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise ApiError("Not found", 404)
        if not target.is_file():
            raise ApiError("Not found", 404)
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if mime.startswith("text/") or mime in ("application/javascript", "application/json", "image/svg+xml"):
            mime += "; charset=utf-8" if not mime.startswith("image/") else ""
        self._send(
            200,
            target.read_bytes(),
            mime,
            {"Cache-Control": "no-cache"},
        )

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 3_000_000:
            raise ApiError("Request is too large.", 413)
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError("Invalid JSON body.", 400)
        if not isinstance(data, dict):
            raise ApiError("Invalid request body.", 400)
        return data

    # ---------- GET ---------- #

    def do_GET(self):
        try:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            if path in ("/", "/index.html"):
                self._serve_static("index.html")
            elif path.startswith("/static/"):
                self._serve_static(path[len("/static/"):])
            elif path in ("/favicon.ico", "/favicon.svg"):
                self._serve_static("favicon.svg")
            elif path == "/api/health":
                self._json(200, {
                    "ok": True,
                    "ytdlp": bool(YTDLP_BIN),
                    "ffmpeg": bool(FFMPEG_BIN),
                    "jsRuntime": bool(JS_RUNTIME_ARGS),
                    "platform": "windows" if IS_WINDOWS else "posix",
                })
            elif path == "/api/cover":
                self._handle_cover(query)
            elif path.startswith("/api/jobs/"):
                self._handle_job_get(path)
            else:
                raise ApiError("Not found", 404)
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._json(500, {"error": "Internal server error."})

    def _handle_cover(self, query: dict):
        url = (query.get("url") or [""])[0]
        if not valid_cover_url(url):
            raise ApiError("Invalid cover URL.", 400)
        name = clean_text((query.get("name") or ["cover"])[0], 120) or "cover"
        name = safe_filename(name)
        if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            name += ".jpg"
        try:
            _, _, data = http_get(url, timeout=15, max_bytes=10_000_000)
        except Exception:
            raise ApiError("Could not fetch the cover art.", 502)
        mime = sniff_image_mime(data)
        if mime == "application/octet-stream":
            raise ApiError("Cover art was not a valid image.", 502)
        ascii_name = safe_filename(name, 180)
        quoted = urllib.parse.quote(name, safe="")
        self._send(
            200,
            data,
            mime,
            {
                "Cache-Control": "public, max-age=3600",
                "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}",
            },
        )

    def _handle_job_get(self, path: str):
        parts = [p for p in path.split("/") if p]
        # ["api", "jobs", id] or ["api", "jobs", id, "file"]
        if len(parts) < 3:
            raise ApiError("Not found", 404)
        job = get_job(parts[2])
        if not job:
            raise ApiError("Job not found (it may have expired).", 404)
        if len(parts) == 3:
            self._json(200, job.snapshot())
            return
        if len(parts) == 4 and parts[3] == "file":
            if job.status != "done" or not job.file_path:
                raise ApiError("File is not ready yet.", 409)
            file_path = Path(job.file_path)
            ctype = "application/zip" if job.kind == "zip" else "audio/mpeg"
            self._serve_file(file_path, ctype, job.filename or file_path.name)
            return
        raise ApiError("Not found", 404)

    # ---------- POST ---------- #

    def do_POST(self):
        try:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            data = self._read_json()
            if path == "/api/resolve":
                entity = resolve_spotify(data.get("url", ""))
                self._json(200, entity)
            elif path == "/api/playlist-page":
                sid = str(data.get("id") or "").strip()
                if not re.fullmatch(r"[A-Za-z0-9]{10,40}", sid):
                    raise ApiError("Invalid playlist id.")
                raw_page = data.get("page", 1)
                if isinstance(raw_page, bool) or raw_page is None:
                    raise ApiError("Invalid page number.")
                try:
                    page = int(raw_page)
                except (TypeError, ValueError):
                    raise ApiError("Invalid page number.")
                if page < 1 or page > 500:
                    raise ApiError("Invalid page number.")
                self._json(200, resolve_playlist_page(sid, page))
            elif path == "/api/preview":
                tid = str(data.get("id") or "").strip()
                if not re.fullmatch(r"[A-Za-z0-9]{10,40}", tid):
                    raise ApiError("Invalid track id.")
                self._json(200, {"preview": fetch_track_preview(tid)})
            elif path == "/api/download":
                track = sanitize_track(data.get("track"), 0)
                job = Job("track", title=f"{track['artists']} - {track['title']}", total=1)
                add_job(job)
                EXECUTOR.submit(run_track_job, job, track)
                self._json(202, {"jobId": job.id})
            elif path == "/api/zip":
                raw_tracks = data.get("tracks")
                if not isinstance(raw_tracks, list) or not raw_tracks:
                    raise ApiError("No tracks were provided.")
                if len(raw_tracks) > MAX_TRACKS_PER_JOB:
                    raise ApiError(f"Too many tracks (max {MAX_TRACKS_PER_JOB}).")
                tracks = [sanitize_track(t, i) for i, t in enumerate(raw_tracks)]
                name = clean_text(data.get("name"), 120) or "spotify-download"
                job = Job("zip", title=name, total=len(tracks))
                add_job(job)
                EXECUTOR.submit(run_zip_job, job, name, tracks)
                self._json(202, {"jobId": job.id})
            else:
                raise ApiError("Not found", 404)
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._json(500, {"error": "Internal server error."})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _configure_stdio() -> None:
    """Make console output UTF-8 safe (Windows consoles often default to cp1252)."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            try:
                setattr(sys, stream_name, open(os.devnull, "w", encoding="utf-8"))
            except OSError:
                pass
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def _missing_tools() -> list[str]:
    missing = []
    if not YTDLP_BIN:
        missing.append("yt-dlp")
    if not FFMPEG_BIN:
        missing.append("ffmpeg")
    return missing


def _prepare_dirs() -> None:
    for directory in (TRACK_CACHE, JOBS_DIR, TMP_DIR, TRACK_META_DIR):
        directory.mkdir(parents=True, exist_ok=True)
    cleanup_old_jobs()


def _local_url(host: str, port: int) -> str:
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}"


def _is_larrys_songs_running(port: int) -> bool:
    """Return True when a Larry's Songs server already answers on this local port."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.75)
        conn.request("GET", "/api/health")
        resp = conn.getresponse()
        body = resp.read(4096)
        conn.close()
        if resp.status != 200:
            return False
        data = json.loads(body.decode("utf-8", "replace"))
        return bool(isinstance(data, dict) and data.get("ok"))
    except Exception:
        return False


def _is_addr_in_use(exc: OSError) -> bool:
    winerror = getattr(exc, "winerror", None)
    if winerror == 10048:  # WSAEADDRINUSE
        return True
    return getattr(exc, "errno", None) in (errno.EADDRINUSE, 48, 98, 10048)


def _bind_server(preferred_port: int, host: str = HOST) -> tuple[Server, int]:
    """Bind the preferred port, or the next free loopback port if it is taken."""
    last_error: OSError | None = None
    for port in range(preferred_port, min(65535, preferred_port + 20) + 1):
        try:
            return Server((host, port), Handler), port
        except OSError as exc:
            if not _is_addr_in_use(exc):
                raise
            last_error = exc
    raise last_error or OSError("No free local port found.")


def _open_browser(url: str) -> None:
    try:
        if IS_WINDOWS and hasattr(os, "startfile"):
            os.startfile(url)  # type: ignore[attr-defined]
            return
    except Exception:
        pass
    try:
        webbrowser.open(url, new=2)
    except Exception:
        print(f"  Open this URL in your browser: {url}")


def _run_self_test() -> int:
    """Check bundled tools, JS runtime and static files, then exit."""
    checks: list[tuple[str, list[str]]] = [
        ("yt-dlp", [YTDLP_BIN, "--version"] if YTDLP_BIN else []),
        ("ffmpeg", [FFMPEG_BIN, "-version"] if FFMPEG_BIN else []),
    ]
    if len(JS_RUNTIME_ARGS) >= 2 and ":" in JS_RUNTIME_ARGS[1]:
        _kind, runtime_path = JS_RUNTIME_ARGS[1].split(":", 1)
        checks.append(("js-runtime", [runtime_path, "--version"]))
    else:
        checks.append(("js-runtime", []))

    failures: list[str] = []
    for name, command in checks:
        if not command or not Path(command[0]).is_file() and not shutil.which(command[0]):
            print(f"{name}: MISSING")
            failures.append(name)
            continue
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                env=SUBPROC_ENV,
                creationflags=SUBPROC_FLAGS,
            )
            output = (proc.stdout or proc.stderr or "").strip().splitlines()
            first_line = output[0][:120] if output else ""
            if proc.returncode == 0:
                print(f"{name}: OK - {first_line} [{command[0]}]")
            else:
                print(f"{name}: FAIL (exit {proc.returncode}) - {first_line} [{command[0]}]")
                failures.append(name)
        except Exception as exc:
            print(f"{name}: FAIL - {exc} [{command[0]}]")
            failures.append(name)

    static_ok = (STATIC_DIR / "index.html").is_file() and (STATIC_DIR / "style.css").is_file()
    print(f"static: {'OK' if static_ok else 'MISSING'} [{STATIC_DIR}]")
    if not static_ok:
        failures.append("static")
    print(f"cache: {CACHE_ROOT}")
    print(f"platform: {'windows' if IS_WINDOWS else 'posix'}")
    print("self-test:", "PASS" if not failures else "FAIL (" + ", ".join(failures) + ")")
    return 0 if not failures else 1


def _pause_on_error() -> None:
    """Keep a double-clicked Windows console open long enough to read an error."""
    if os.environ.get("CI"):
        return
    try:
        if sys.stdin and sys.stdin.isatty():
            input("Press Enter to close...")
    except Exception:
        pass


def run_desktop(argv: list[str] | None = None) -> int:
    """Friendly launcher for the portable Windows EXE (also works everywhere)."""
    _configure_stdio()
    parser = argparse.ArgumentParser(
        prog="LarrysSongs",
        description="Larry's Songs desktop launcher — starts the local server and opens your browser.",
    )
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    parser.add_argument("--port", type=int, default=None, help="preferred local port (default 8765)")
    parser.add_argument("--host", default=None, help="interface to bind (default 127.0.0.1)")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--self-test", action="store_true", help="check bundled tools and exit")
    args, _unknown = parser.parse_known_args(argv)
    if args.version:
        print("Larry's Songs 1.0")
        return 0
    if args.self_test:
        return _run_self_test()

    host = args.host or HOST
    preferred_port = args.port if args.port is not None else PORT
    if preferred_port < 1 or preferred_port > 65535:
        print("Invalid port number.", file=sys.stderr)
        return 2
    no_browser = args.no_browser or os.environ.get("LARRYS_SONGS_NO_BROWSER", "").strip() not in ("", "0", "false", "False")

    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("LarrysSongs")
        except Exception:
            pass

    # Reuse an existing Larry's Songs instance instead of starting a duplicate.
    if _is_larrys_songs_running(preferred_port):
        existing_url = f"http://127.0.0.1:{preferred_port}"
        print(f"Larry's Songs is already running at {existing_url}")
        if not no_browser:
            _open_browser(existing_url)
        return 0

    missing = _missing_tools()
    if missing:
        print(f"Missing required program(s): {', '.join(missing)}", file=sys.stderr)
        if IS_WINDOWS:
            print("This EXE is meant to be portable and self-contained; please re-download it.", file=sys.stderr)
        else:
            print("Install them first (e.g. sudo pacman -S yt-dlp ffmpeg).", file=sys.stderr)
        _pause_on_error()
        return 1
    if not (STATIC_DIR / "index.html").is_file():
        print(f"Static files not found in {STATIC_DIR}", file=sys.stderr)
        _pause_on_error()
        return 1

    _prepare_dirs()
    try:
        httpd, actual_port = _bind_server(preferred_port, host)
    except OSError as exc:
        print(f"Could not listen on {host}:{preferred_port}: {exc}", file=sys.stderr)
        _pause_on_error()
        return 1

    url = _local_url(host, actual_port)
    print()
    print("  Larry's Songs 1.0" if IS_WINDOWS else "  Larry's Songs is running")
    print(f"  -> {url}")
    print(f"  cache: {CACHE_ROOT}")
    if no_browser:
        print("  Browser auto-open is off; open the URL above manually.")
    else:
        print("  Opening your browser...")
    print("  Keep this window open while you use Larry's Songs; close it to quit.")
    print("  Press Ctrl+C to stop.")
    print(flush=True)

    server_thread = threading.Thread(
        target=httpd.serve_forever, name="larrys-songs-http", daemon=True
    )
    server_thread.start()

    if not no_browser:
        def _open_later() -> None:
            time.sleep(0.25)
            _open_browser(url)

        threading.Thread(target=_open_later, name="larrys-songs-browser", daemon=True).start()

    try:
        while server_thread.is_alive():
            server_thread.join(0.5)
    except KeyboardInterrupt:
        print("\nStopping Larry's Songs...")
    finally:
        try:
            httpd.shutdown()
        except Exception:
            pass
        httpd.server_close()
        EXECUTOR.shutdown(wait=False, cancel_futures=True)
    return 0


def main() -> int:
    _configure_stdio()
    missing = _missing_tools()
    if missing:
        print(f"Missing required program(s): {', '.join(missing)}", file=sys.stderr)
        print("Install them first (e.g. sudo pacman -S yt-dlp ffmpeg).", file=sys.stderr)
        return 1
    if not (STATIC_DIR / "index.html").is_file():
        print(f"Static files not found in {STATIC_DIR}", file=sys.stderr)
        return 1

    _prepare_dirs()

    try:
        httpd = Server((HOST, PORT), Handler)
    except OSError as exc:
        print(f"Could not listen on {HOST}:{PORT}: {exc}", file=sys.stderr)
        print("Is Larry's Songs already running? Try opening http://127.0.0.1:%d" % PORT, file=sys.stderr)
        print("Or pick another port: LARRYS_SONGS_PORT=8766 ./run.sh", file=sys.stderr)
        return 1
    print()
    print("  Larry's Songs is running")
    print(f"  -> http://{HOST}:{PORT}")
    print(f"  cache: {CACHE_ROOT}")
    print("  Press Ctrl+C to stop.")
    print(flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Larry's Songs…")
    finally:
        httpd.server_close()
        EXECUTOR.shutdown(wait=False, cancel_futures=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_desktop())
