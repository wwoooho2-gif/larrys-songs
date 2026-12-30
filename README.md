# SkyDL — a luminous Spotify downloader for your own machine

A self-hosted recreation of [spotdl.cc](https://spotdl.cc) wrapped in an original,
**Sky: Children of the Light**-inspired look: a dawn sky with drifting clouds, warm sun glow
and floating light motes. Paste a Spotify link, pick tracks, and download **320 kbps MP3**
files with **640×640 cover art** and complete **ID3 tags** — or a whole album/playlist as one
numbered ZIP.

Everything runs locally at <http://127.0.0.1:8765>. No accounts, no ads, no trackers, no
uploads. Built with Python's standard library plus the `yt-dlp` and `ffmpeg` binaries.

> **Personal use only.** Use SkyDL for personal archiving and content you have the right to
> download. Respect copyright law and the terms of service of Spotify and YouTube.
> SkyDL is an independent project and is not affiliated with Spotify, YouTube, or
> thatgamecompany. All UI artwork, logos and animations are original CSS/SVG — no game assets
> are bundled.

## Quick start

```bash
~/spotdl-local/run.sh            # foreground server on http://127.0.0.1:8765
# or
~/spotdl-local/launch.sh         # start in background (if needed) + open in browser
```

Then open <http://127.0.0.1:8765>. A **SkyDL** entry is also installed in the desktop app
launcher (`~/.local/share/applications/spotdl-local.desktop`).

Run it automatically at login (optional):

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/spotdl-local.service <<'EOF'
[Unit]
Description=SkyDL - Spotify to MP3 downloader
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/spotdl-local
ExecStart=/usr/bin/python3 %h/spotdl-local/server.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now spotdl-local.service
```

(Stop the foreground/nohup instance first so port 8765 is free.)

## The Sky-inspired interface

- **Living backdrop** — fixed gradient sky from pastel blue to warm dawn peach, a softly
  breathing sun, three parallax layers of drifting SVG clouds, twinkling stars and golden
  light motes floating upward.
- **Frosted glass** — translucent cards with backdrop blur, warm gold accents, soft
  serif headings and coral/violet gradients.
- **Motion with purpose**:
  - skeleton shimmer card while a link is resolving;
  - row-by-row stagger animation when a result loads;
  - in-button progress fill + shimmer for single downloads, ZIP jobs and per-row buttons;
  - sweeping highlight on tracks being fetched in a ZIP, animated check pop when done;
  - animated equalizer bars in the active track row and in the floating preview player;
  - toast notifications with a draining countdown bar;
  - scroll-reveal sections and gentle hover lifts on cards.
- **Accessible** — high-contrast text, visible focus rings, keyboard-friendly controls, and
  a `prefers-reduced-motion` mode that disables drifting clouds, motes and animations.
- **Responsive** — fluid layout tested from 390 px phones up to wide desktops.

## Features

- **Track / album / playlist / artist links** (`open.spotify.com/...`, `spotify:...` URIs,
  and `spotify.link` share links — artist links resolve to the top-tracks embed).
- **320 kbps MP3** encoded with ffmpeg, 44.1 kHz stereo, ID3v2.3 tags: title, artist,
  album (for album links), track number.
- **HD cover art**: 640×640 artwork is upgraded from Spotify's CDN and embedded as the MP3
  front-cover attached picture. "Download Cover (HD)" saves just the JPEG.
- **Single-track downloads** and **batch ZIP downloads** (parallel workers, numbered
  filenames, partial-failure reporting).
- **30-second preview player** using Spotify's public preview URLs, with seek bar, animated
  equalizer, and a floating player bar.
- **Track filtering**, per-row progress (searching → downloading → converting → done),
  cached tracks so repeats and ZIPs are instant.
- **Local-only HTTP server** bound to `127.0.0.1`, cover proxy restricted to Spotify CDN
  hosts, path-traversal-safe static serving.

## How it works

1. **Metadata** — the server fetches `https://open.spotify.com/embed/<type>/<id>`, parses
   the embedded `__NEXT_DATA__` JSON, and normalizes tracks, artists, durations, preview
   URLs, and cover URLs. No Spotify account, API key, or Premium is needed. Public playlist
   embeds expose up to 50 tracks; jobs are capped at 100 tracks.
2. **Matching** — for each track, `yt-dlp "ytsearch8:<artist> - <title>"` lists candidates,
   which are scored by title/artist word overlap, duration proximity to Spotify's duration,
   "Topic"/official-audio channel bonuses, and views. The best candidate is tried first
   (with one fallback).
3. **Download & convert** — `yt-dlp` grabs `bestaudio`, then `ffmpeg` encodes libmp3lame at
   320 kbps and embeds the Spotify cover + ID3 tags. The result is stored atomically in the
   track cache.
4. **Jobs** — the browser starts a job (`POST /api/download` or `POST /api/zip`), polls
   `GET /api/jobs/<id>` for progress, and downloads the finished file from
   `GET /api/jobs/<id>/file`.

If YouTube needs a JavaScript runtime, the server auto-detects `node` (including mise
installs) and passes `--js-runtimes node:<path>` to yt-dlp.

## Project layout

```
spotdl-local/
├── server.py            # stdlib HTTP server + Spotify embed parser + yt-dlp/ffmpeg pipeline
├── run.sh               # foreground launcher
├── launch.sh            # start-if-needed + open browser (used by the app launcher entry)
├── static/
│   ├── index.html       # page markup (Sky backdrop, hero, features, FAQ, player)
│   ├── style.css        # Sky-inspired luminous theme, animations, responsive layout
│   ├── app.js           # UI logic: resolve, downloads, ZIP, filter, player, motion
│   └── favicon.svg      # original sun-over-clouds mark
├── spotdl-local.desktop # desktop entry (installed copy in ~/.local/share/applications/)
└── README.md
```

## API (local)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | `{ok, ytdlp, ffmpeg}` |
| `POST` | `/api/resolve` | `{url}` → normalized collection/track metadata |
| `POST` | `/api/download` | `{track}` → `{jobId}` (single MP3 job) |
| `POST` | `/api/zip` | `{name, tracks[]}` → `{jobId}` (ZIP job) |
| `GET` | `/api/jobs/<id>` | job status/progress snapshot |
| `GET` | `/api/jobs/<id>/file` | finished MP3 or ZIP download |
| `GET` | `/api/cover?url=...&name=...` | proxied cover JPEG download (Spotify CDN only) |

## Files, cache, and configuration

- Track cache: `~/.cache/spotdl-local/tracks/<spotify-track-id>.mp3` (reused forever;
  delete it to force a fresh download).
- Job files: `~/.cache/spotdl-local/jobs/<job-id>/` (cleaned after 48 h at startup).
- Temp workspace: `~/.cache/spotdl-local/tmp/`.

Environment variables (names kept for compatibility):

| Variable | Default | Notes |
| --- | --- | --- |
| `SPOTDL_LOCAL_PORT` | `8765` | HTTP port |
| `SPOTDL_LOCAL_HOST` | `127.0.0.1` | Bind address (keep local unless you know why) |
| `SPOTDL_LOCAL_CACHE` | `~/.cache/spotdl-local` | Cache/root directory |
| `YTDLP_BIN` / `FFMPEG_BIN` | auto-detected | Override binary paths |

## Troubleshooting

- **A track matches the wrong video / fails** — matching is automatic; remix/live/regional
  uploads can confuse it. Click **Retry**. Keep yt-dlp current: `sudo pacman -Syu yt-dlp`.
- **YouTube extraction warnings / no audio** — make sure `node` is installed (it is on this
  machine via mise) so yt-dlp can solve YouTube's JS challenges.
- **"Could not read metadata" / 404** — the item may be private, region-locked, or removed;
  only public Spotify content resolves through the embed.
- **Port already in use** — `SPOTDL_LOCAL_PORT=8766 ~/spotdl-local/run.sh`.
- **Preview unavailable** — not every track has a 30-second preview URL; downloading still
  works.
- **Playlist longer than 50 tracks** — Spotify's public embed only lists the first 50.

## Credits & disclaimer

UI concept inspired by the luminous, serene mood of *Sky: Children of the Light*; all
code, copy, SVG art and styling here are original and released for personal use. Not
affiliated with thatgamecompany, Spotify, or YouTube. Powered by
[yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org).
