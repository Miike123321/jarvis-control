#!/bin/zsh
set -eu
cd -- "${0:A:h}"
url="http://127.0.0.1:8765"
target="$url"
if [[ "${1:-}" == "--setup" ]]; then target="$url/setup"; fi
if curl --fail --silent --max-time 2 "$url/api/state" >/dev/null; then
  open "$target"
  exit
fi
(
  for attempt in {1..30}; do
    if curl --fail --silent --max-time 1 "$url/api/state" >/dev/null; then
      open "$target"
      exit
    fi
    sleep 0.25
  done
) &
exec python3 server.py
