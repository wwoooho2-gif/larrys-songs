# Larry's Songs — a crisp, crimson-bright Spotify downloader for your own machine

A self-hosted Spotify downloader with a clean, playful rose-and-crimson look:
a bright white/blush canvas or deep plum dark mode, rose glow, charcoal ink,
round-glasses logo mark and drifting sparkles. Paste a Spotify link, pick tracks,
and download **320 kbps MP3** files with **640×640 cover art** and complete **ID3 tags** — or
a whole album / playlist page as one numbered ZIP.

Long playlists are split into **pages of 100 songs** so you can page through the entire
playlist and download each set of 100 as its own ZIP.

Everything runs locally at <http://127.0.0.1:8765> (or via systemd at login). No accounts,
no ads, no trackers, no uploads. Built with Python's standard library plus the `yt-dlp`
and `ffmpeg` binaries.

> **Personal use only.** Use Larry's Songs for personal archiving and content you have the right
> to download. Respect copyright law and the terms of service of Spotify and YouTube.

[![Download for Windows](https://img.shields.io/badge/Download-Windows%20EXE-0078d4?logo=windows)](https://github.com/wwoooho2-gif/larrys-songs/releases/latest/download/LarrysSongs.exe)
[![Download for Linux](https://img.shields.io/badge/Download-Linux%20x64-fcc624?logo=linux&logoColor=black)](https://github.com/wwoooho2-gif/larrys-songs/releases/latest/download/LarrysSongs-linux-x64.tar.gz)
[![Latest release](https://img.shields.io/github/v/release/wwoooho2-gif/larrys-songs)](https://github.com/wwoooho2-gif/larrys-songs/releases/latest)
[![Open in GitHub Codespaces](https://img.shields.io/badge/Open%20in%20GitHub%20Codespaces-181717?logo=github)](https://github.com/codespaces/new?hide_repo_select=true&ref=main&repo=wwoooho2-gif/larrys-songs)

Every bug fix or improvement pushed to `main` automatically builds **Windows** and **Linux**
packages and publishes a new versioned GitHub release.

---

## 🪟 Windows: one-file EXE (no setup)

Download **[LarrysSongs.exe](https://github.com/wwoooho2-gif/larrys-songs/releases/latest/download/LarrysSongs.exe)**
([release page](https://github.com/wwoooho2-gif/larrys-songs/releases/latest))
and double-click it — it bundles `yt-dlp`, `FFmpeg`, `Node.js` and the UI, starts the local server
and opens your browser. Nothing to install. See **[WINDOWS_SETUP.md](WINDOWS_SETUP.md)** for the
full step-by-step guide and alternative Python/npm methods.

## 🐧 Linux: portable tarball (bundled tools)

Download **[LarrysSongs-linux-x64.tar.gz](https://github.com/wwoooho2-gif/larrys-songs/releases/latest/download/LarrysSongs-linux-x64.tar.gz)**
([release page](https://github.com/wwoooho2-gif/larrys-songs/releases/latest)), then extract and run:

```bash
tar -xzf LarrysSongs-linux-x64.tar.gz
cd LarrysSongs-linux-x64
./larrys-songs
```

The tarball bundles `yt-dlp`, `FFmpeg`, `Node.js` and the UI; it only needs Python 3, which is
preinstalled on most desktop Linux distributions. Add `--no-browser --port 8765` for headless
mode, or `--self-test` to verify the bundled tools.

---

## 📸 Website Previews

### 1. Dark Mode (Home)
![Dark Home Preview](assets/previews/02_dark_home.png)

### 2. Light Mode (Home)
![Light Home Preview](assets/previews/01_light_home.png)

### 3. Album View & Tracks (Dark Mode)
![Dark Album Preview](assets/previews/04_dark_album.png)

### 4. Interactive Preview Player (Dark Mode)
![Dark Player Preview](assets/previews/05_dark_player.png)

### 5. 200-Song Playlist with Pager (Dark Mode)
![Dark Playlist Pager Preview](assets/previews/06_dark_playlist_page1.png)

### 6. Mobile Layout (390px Dark Mode)
![Mobile Dark Preview](assets/previews/07_mobile_dark_home.png)

---

## Quick start (npm)

**Prerequisites:** Python 3, `yt-dlp`, and `ffmpeg` installed on your PATH.
See **[WINDOWS_SETUP.md](WINDOWS_SETUP.md)** for step-by-step Windows instructions.

```bash
# From a clone of the repo (or after `npm install -g .`):
npm install
npm start
# or:
npx .
# or globally:
npm install -g .
larrys-songs
```

The launcher starts the local server and opens <http://127.0.0.1:8765> in your browser.
Set `PORT=9876` or `LARRYS_SONGS_PORT=9876` to change the port.

## Quick start (Python / Linux)

```bash
~/larrys-songs/run.sh            # foreground server on http://127.0.0.1:8765
# or
~/larrys-songs/launch.sh         # start in background + open in browser
```

Then open <http://127.0.0.1:8765>. A **Larry's Songs** entry is also installed in the desktop app
launcher (`~/.local/share/applications/larrys-songs.desktop`).

## Run automatically at login (systemd user service)

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/larrys-songs.service <<'EOF'
[Unit]
Description=Larrys Songs - Spotify to MP3 downloader
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/larrys-songs
ExecStart=/usr/bin/python3 %h/larrys-songs/server.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now larrys-songs.service
```

## Features
- **Light & dark themes** with a one-click navbar toggle, saved preference and system-theme detection.
- **Studio 320 kbps MP3** encoding with complete ID3 tags and embedded 640×640 cover art.
- **100-song playlist pagination** — browse massive playlists page by page with dedicated per-page ZIP downloads.
- **Interactive preview player** — play 30-second audio previews in a floating bottom player with equalizer bars.
- **Local-only HTTP server** bound to `127.0.0.1`, cover proxy restricted to Spotify CDN hosts, path-traversal-safe static serving.
