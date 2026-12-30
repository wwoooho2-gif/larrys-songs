# CrimsonDL — a crisp, crimson-bright Spotify downloader for your own machine

A self-hosted recreation of [spotdl.cc](https://spotdl.cc) with a clean, playful
white-and-crimson look inspired by rose-haired anime energy: a bright white canvas, rose glow,
charcoal ink, round-glasses logo mark and drifting sparkles. Paste a Spotify link, pick tracks,
and download **320 kbps MP3** files with **640×640 cover art** and complete **ID3 tags** — or
a whole album / playlist page as one numbered ZIP.

Long playlists are split into **pages of 100 songs** so you can page through the entire
playlist and download each set of 100 as its own ZIP.

Everything runs locally at <http://127.0.0.1:8765>. No accounts, no ads, no trackers, no
uploads. Built with Python's standard library plus the `yt-dlp` and `ffmpeg` binaries.

> **Personal use only.** Use CrimsonDL for personal archiving and content you have the right
> to download. Respect copyright law and the terms of service of Spotify and YouTube.
> CrimsonDL is an independent project and is not affiliated with Spotify, YouTube, or any
> rights holders. All UI artwork, icons and animations are original CSS/SVG — no third-party
> artwork is bundled.

## Quick start

```bash
~/spotdl-local/run.sh            # foreground server on http://127.0.0.1:8765
# or
~/spotdl-local/launch.sh         # start in background (if needed) + open in browser
```

Then open <http://127.0.0.1:8765>. A **CrimsonDL** entry is also installed in the desktop app
launcher (`~/.local/share/applications/spotdl-local.desktop`).

Run it automatically at login (optional):

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/spotdl-local.service <<'EOF'
[Unit]
Description=CrimsonDL - Spotify to MP3 downloader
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

## The crimson-and-rose interface

- **Clean white stage** — bright white/blush canvas with soft rose glows, a faint dot grid and
  drifting four-point sparkles; no clutter.
- **Glasses + sparkle identity** — original logo mark (crimson rounded square, round glasses
  and a white sparkle) used in the navbar, footer and favicon.
- **Crimson accents** — charcoal headlines with rose-to-crimson gradient highlights, crisp
  white cards, subtle borders and pink shadows.
- **Dark mode button** — the moon/sun button in the navbar switches between the bright
  white-rose theme and a deep plum-ink theme with glowing rose accents. It follows your
  system preference first, remembers your choice in `localStorage`, updates the mobile
  browser theme colour, and has no flash-of-wrong-theme on reload.
- **Motion with purpose**:
  - skeleton shimmer card while a link or playlist page is resolving;
  - row-by-row stagger animation when a result or page loads;
  - in-button progress fill for single downloads, ZIP jobs and per-row buttons;
  - active-row highlight + animated equalizer bars while a track is fetching in a ZIP;
  - floating preview player with its own equalizer and seek bar;
  - toast notifications with a draining countdown bar;
  - scroll-reveal sections and gentle hover lifts on cards.
- **Accessible** — high-contrast charcoal text, visible crimson focus rings, keyboard-friendly
  controls, and a `prefers-reduced-motion` mode that disables background and UI motion.
- **Responsive** — fluid layout tested from 390 px phones up to wide desktops.

## Playlist pagination

- Playlists with more than 100 tracks show a **pager** above and below the track list:
  **Previous / Next** plus page dots, `Page X of Y` and `Tracks A–B of N`.
- Each page holds up to **100 tracks**; track numbers stay continuous across pages
  (101–200 on page 2, and so on).
- **Download Page N (ZIP)** packages the current page (up to 100 songs); individual row
  buttons download single tracks from that page.
- The filter box filters the currently visible page.
- Page loads show the skeleton card while metadata for the next 100 tracks is fetched.

## Features

- **Track / album / playlist / artist links** (`open.spotify.com/...`, `spotify:...` URIs,
  and `spotify.link` share links — artist links resolve to the top-tracks embed).
- **Full playlist track lists** even past Spotify's 100-track embed limit, retrieved via
  Spotify's public web-player playlist service, paginated 100 tracks at a time.
- **320 kbps MP3** encoded with ffmpeg, 44.1 kHz stereo, ID3v2.3 tags: title, artist,
  album (for album links), track number.
- **HD cover art**: 640×640 artwork is upgraded from Spotify's CDN and embedded as the MP3
  front-cover attached picture. "Download Cover (HD)" saves just the JPEG.
- **Single-track downloads** and **batch ZIP downloads** (parallel workers, numbered
  filenames, partial-failure reporting).
- **30-second preview player** using Spotify's public preview URLs, with seek bar, animated
  equalizer, and a floating player bar. Previews on later playlist pages are fetched lazily
  the first time you press play and cached on disk.
- **Track filtering**, per-row progress (searching → downloading → converting → done),
  cached tracks so repeats and ZIPs are instant.
- **Light & dark themes** with a one-click navbar toggle, saved preference and system-theme
  detection.
- **Local-only HTTP server** bound to `127.0.0.1`, cover proxy restricted to Spotify CDN
  hosts, path-traversal-safe static serving.

## How it works

1. **Metadata** — the server fetches `https://open.spotify.com/embed/<type>/<id>`, parses
   the embedded `__NEXT_DATA__` JSON, and normalizes tracks, artists, durations, preview
   URLs, and cover URLs. No Spotify account, API key, or Premium is needed.
   For playlists, the embed also yields the anonymous web-player session used to call
   Spotify's playlist and track metadata services, so the full ordered track list is
   available; the embed's first 100 tracks are used directly and later pages fetch per-track
   metadata in parallel (cached in `~/.cache/spotdl-local/meta/tracks/`). If the playlist
   service is unavailable, the server falls back to the embed tracks and flags the result
   as partial.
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
├── server.py            # stdlib HTTP server + embed/spclient metadata + yt-dlp/ffmpeg pipeline
├── run.sh               # foreground launcher
├── launch.sh            # start-if-needed + open browser (used by the app launcher entry)
├── static/
│   ├── index.html       # page markup (hero, search, features, FAQ, pager skeleton, player)
│   ├── style.css        # light + dark crimson/rose themes, animations, responsive layout
│   ├── app.js           # UI logic: resolve, pagination, downloads, ZIP, filter, previews
│   └── favicon.svg      # original glasses + sparkle mark
├── spotdl-local.desktop # desktop entry (installed copy in ~/.local/share/applications/)
└── README.md
```

## API (local)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | `{ok, ytdlp, ffmpeg}` |
| `POST` | `/api/resolve` | `{url}` → normalized collection/track metadata (page 1, plus `page`, `pageSize`, `totalPages`, `totalTracks`, `hasPrev`, `hasNext`) |
| `POST` | `/api/playlist-page` | `{id, page}` → normalized page of up to 100 tracks for a playlist |
| `POST` | `/api/preview` | `{id}` → `{preview}` (lazy 30-second preview lookup, cached) |
| `POST` | `/api/download` | `{track}` → `{jobId}` (single MP3 job) |
| `POST` | `/api/zip` | `{name, tracks[]}` → `{jobId}` (ZIP job, max 100 tracks) |
| `GET` | `/api/jobs/<id>` | job status/progress snapshot |
| `GET` | `/api/jobs/<id>/file` | finished MP3 or ZIP download |
| `GET` | `/api/cover?url=...&name=...` | proxied cover JPEG download (Spotify CDN only) |

## Files, cache, and configuration

- Track cache: `~/.cache/spotdl-local/tracks/<spotify-track-id>.mp3` (reused forever;
  delete it to force a fresh download).
- Track metadata cache: `~/.cache/spotdl-local/meta/tracks/<spotify-track-id>.json`
  (title, artist, album, duration, cover, and lazily checked preview URL; cleaned after 60 days).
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
  works. Previews on pages after page 1 load on first click.
- **Long playlist shows "Only the first 100 tracks could be loaded"** — Spotify's playlist
  service did not answer; press Download again in a moment to retry.
- **Switching pages while a download is running** — wait for the current ZIP or single
  download to finish; CrimsonDL won't switch pages mid-job.

## Credits & disclaimer

UI concept and code are original, styled around a clean white, crimson and rose palette
with an original glasses-and-sparkle mark, released for personal use. Not affiliated with
Spotify, YouTube, or any rights holders. Powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp)
and [FFmpeg](https://ffmpeg.org).
