#!/usr/bin/env bash
# Launch CrimsonDL: start the server if needed, then open it in the browser.
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PORT="${SPOTDL_LOCAL_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"
CACHE="${SPOTDL_LOCAL_CACHE:-$HOME/.cache/spotdl-local}"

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
  echo "CrimsonDL failed to start. See $CACHE/server.log" >&2
  exit 1
fi

exec xdg-open "$URL" >/dev/null 2>&1
