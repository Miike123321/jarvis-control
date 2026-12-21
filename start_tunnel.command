#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Tailscale.app/Contents/MacOS:$PATH"
DIR="$(cd "$(dirname "$0")" && pwd)"
TOKEN_FILE="$DIR/../.jarvis-control/remote_token.txt"

if command -v tailscale >/dev/null 2>&1; then
  TS_BIN="$(command -v tailscale)"
elif [ -x "/Applications/Tailscale.app/Contents/MacOS/Tailscale" ]; then
  TS_BIN="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
else
  echo "Tailscale не установлен на Mac."
  echo "Установите бесплатное приложение одним из способов:"
  echo "  1) Через Homebrew: brew install --cask tailscale"
  echo "  2) Или из App Store: найдите «Tailscale» и войдите в аккаунт Google/Apple."
  echo "После входа в Tailscale снова запустите start_tunnel.command."
  exit 1
fi

if [ ! -f "$TOKEN_FILE" ]; then
  python3 -c "import sys; sys.path.insert(0, '$DIR'); import remote_bridge; print(remote_bridge.ensure_token())" >/dev/null
fi

TOKEN="$(cat "$TOKEN_FILE")"

echo "Проверяю статус Tailscale..."
if ! "$TS_BIN" status >/dev/null 2>&1; then
  echo "Tailscale установлен, но ещё не выполнен вход."
  echo "Откройте приложение Tailscale в верхнем меню Mac и нажмите Log in, затем запустите скрипт повторно."
  exit 1
fi

DNS_NAME="$("$TS_BIN" status --json 2>/dev/null | python3 -c 'import sys,json; d=json.load(sys.stdin); print((d.get("Self",{}).get("DNSName") or "").rstrip("."))' 2>/dev/null || true)"

echo "Включаю постоянный Tailscale Funnel для порта 8765..."
"$TS_BIN" funnel --bg 8765

echo "============================================================"
echo "J.A.R.V.I.S. Control · Постоянный Tailscale Funnel включён"
echo "------------------------------------------------------------"
if [ -n "$DNS_NAME" ]; then
  echo "Постоянный домен Mac Air: $DNS_NAME"
  echo "  • Claude / ChatGPT (Remote MCP): https://$DNS_NAME/mcp"
  echo "  • Gemini (Google Sheets мост):   домен = $DNS_NAME"
else
  echo "Проверьте ваш постоянный адрес командой: $TS_BIN funnel status"
fi
echo "------------------------------------------------------------"
echo "Секретный Bearer-токен (из .jarvis-control/remote_token.txt):"
echo "  $TOKEN"
echo "------------------------------------------------------------"
echo "Чтобы выключить внешний доступ: $TS_BIN funnel --https=443 off"
echo "============================================================"
"$TS_BIN" funnel status
