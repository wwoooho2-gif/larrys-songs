#!/usr/bin/env bash
# Launch Larry's Songs: start the server if needed, then open it in the browser.
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PORT="${LARRYS_SONGS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"
CACHE="${LARRYS_SONGS_CACHE:-$HOME/.cache/larrys-songs}"

if ! curl -fsS --max-time 1 "$URL/api/health" >/dev/null 2>&1; then
  mkdir -p "$CACHE"
  export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"
  setsid nohup python3 "$DIR/server.py" >"$CACHE/server.log" 2>&1 </dev/null &
  for _ in $(seq 1 40); do
    curl -fsS --max-time 1 "$URL/api/health" >/dev/null 2>&1 && break
    sleep 0.25
  done
fi

if ! curl -fsS --max-time 2 "$URL/api/health" >/dev/null 2>&1; then
  echo "Larry's Songs failed to start. See $CACHE/server.log" >&2
  exit 1
fi

exec xdg-open "$URL" >/dev/null 2>&1
