#!/usr/bin/env bash
# Start Larry's Songs (foreground). Open http://127.0.0.1:8765 in your browser.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
exec python3 server.py "$@"
