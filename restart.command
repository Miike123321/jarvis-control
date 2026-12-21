#!/bin/zsh
set -eu
cd -- "${0:A:h}"
pids=$(lsof -tiTCP:8765 -sTCP:LISTEN 2>/dev/null || true)
if [ -n "$pids" ]; then
  kill $pids 2>/dev/null || true
  sleep 0.6
fi
exec ./start.command
