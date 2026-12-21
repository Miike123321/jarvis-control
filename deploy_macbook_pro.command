#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Tailscale.app/Contents/MacOS:$PATH"

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"
STATE_DIR="$ROOT/.jarvis-control"
PLIST="$HOME/Library/LaunchAgents/com.jarvis.control.plist"
UID_NUM="$(id -u)"
SCHEME="https"

echo "============================================================"
echo "J.A.R.V.I.S. Control · Установка на MacBook Pro (за 1 заход)"
echo "============================================================"

# 1. Поиск Python 3
PYTHON_BIN=""
for cand in \
  "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3" \
  "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3" \
  "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3" \
  "$(command -v python3 2>/dev/null || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ]; then
    PYTHON_BIN="$cand"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "ОШИБКА: python3 не найден. Установите Python 3 (brew install python) и запустите снова."
  exit 1
fi
echo "[1/6] Python: $PYTHON_BIN"

# 2. Подготовка директории состояния, ID устройства (pro) и уникального токена
mkdir -p "$STATE_DIR" "$HOME/Library/LaunchAgents"
chmod 700 "$STATE_DIR"
printf "pro\n" > "$STATE_DIR/local_device.txt"

TOKEN_FILE="$STATE_DIR/remote_token.txt"
if [ ! -f "$TOKEN_FILE" ]; then
  "$PYTHON_BIN" -c "import sys; sys.path.insert(0, '$DIR'); import remote_bridge; remote_bridge.ensure_token()" >/dev/null
fi
chmod 600 "$TOKEN_FILE"
TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"
echo "[2/6] Устройство: pro · Токен готов ($TOKEN_FILE)"

# 3. Установка LaunchAgent (автозапуск + автоперезапуск server.py)
cat > "$PLIST" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>KeepAlive</key>
  <true/>
  <key>Label</key>
  <string>com.jarvis.control</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_BIN}</string>
    <string>${DIR}/server.py</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardErrorPath</key>
  <string>${STATE_DIR}/server.stderr.log</string>
  <key>StandardOutPath</key>
  <string>${STATE_DIR}/server.stdout.log</string>
  <key>ThrottleInterval</key>
  <integer>5</integer>
  <key>WorkingDirectory</key>
  <string>${DIR}</string>
</dict>
</plist>
EOF

# Освободить порт 8765, если был старый процесс, и запустить LaunchAgent
OLD_PID="$(/usr/sbin/lsof -tiTCP:8765 -sTCP:LISTEN 2>/dev/null | head -n 1 || true)"
if [ -n "$OLD_PID" ]; then
  kill -TERM "$OLD_PID" 2>/dev/null || true
  sleep 0.8
fi
/bin/launchctl bootout "gui/$UID_NUM/com.jarvis.control" 2>/dev/null || true
/bin/launchctl bootstrap "gui/$UID_NUM" "$PLIST"
/bin/launchctl kickstart -k "gui/$UID_NUM/com.jarvis.control" 2>/dev/null || true
echo "[3/6] Служба com.jarvis.control установлена и запущена"

# 4. Проверка локального сервера на порту 8765
"$PYTHON_BIN" - << 'PYEOF'
import http.client, json, sys, time
from pathlib import Path
for _ in range(20):
    try:
        c = http.client.HTTPConnection("127.0.0.1", 8765, timeout=2)
        c.request("GET", "/api/remote/info")
        r = c.getresponse()
        body = json.loads(r.read().decode("utf-8"))
        c.close()
        if r.status == 200 and body.get("enabled"):
            print(f"[4/6] Локальный сервер OK (local_device={body.get('local_device')})")
            sys.exit(0)
    except Exception:
        time.sleep(0.5)
print("ОШИБКА: server.py не ответил на 127.0.0.1:8765. Проверьте .jarvis-control/server.stderr.log")
sys.exit(1)
PYEOF

# 5. Проверка и включение постоянного Tailscale Funnel
TS_BIN=""
if command -v tailscale >/dev/null 2>&1; then
  TS_BIN="$(command -v tailscale)"
elif [ -x "/Applications/Tailscale.app/Contents/MacOS/Tailscale" ]; then
  TS_BIN="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
else
  echo "[5/6] Tailscale не найден."
  if command -v brew >/dev/null 2>&1; then
    echo "Устанавливаю Tailscale через Homebrew..."
    brew install --cask tailscale
    TS_BIN="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
  else
    echo "Установите Tailscale из App Store, войдите в свой tailnet и снова запустите deploy_macbook_pro.command."
    exit 1
  fi
fi

if ! "$TS_BIN" status >/dev/null 2>&1; then
  echo "Открываю Tailscale — войдите в тот же аккаунт (tailnet), затем нажмите Enter здесь..."
  open -a Tailscale 2>/dev/null || true
  read -r -p "После входа в Tailscale нажмите Enter: " _
fi

echo "[5/6] Включаю постоянный Tailscale Funnel для порта 8765..."
"$TS_BIN" funnel --bg 8765

DNS_NAME="$("$TS_BIN" status --json 2>/dev/null | "$PYTHON_BIN" -c 'import sys,json; d=json.load(sys.stdin); print((d.get("Self",{}).get("DNSName") or "").rstrip("."))' 2>/dev/null || true)"
if [ -z "$DNS_NAME" ]; then
  echo "Не удалось определить DNS-имя Tailscale. Проверьте: $TS_BIN funnel status"
  exit 1
fi

GEMINI_URL="${SCHEME}://${DNS_NAME}/mcp/${TOKEN}"
CLAUDE_URL="${SCHEME}://${DNS_NAME}/mcp"

# 6. Внешний сквозной тест MCP Streamable HTTP через Tailscale Funnel
echo "[6/6] Проверяю внешний MCP-эндпоинт через Tailscale Funnel..."
"$PYTHON_BIN" - "$DNS_NAME" "$TOKEN" << 'PYEOF'
import http.client, json, sys

host, tok = sys.argv[1], sys.argv[2]
c = http.client.HTTPSConnection(host, 443, timeout=12)

c.request("GET", "/.well-known/oauth-protected-resource")
r0 = c.getresponse(); r0.read()

c.request("HEAD", f"/mcp/{tok}")
r1 = c.getresponse(); r1.read()

init_body = json.dumps({
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "deploy-check", "version": "1.0"}}
}).encode("utf-8")
c.request("POST", f"/mcp/{tok}", body=init_body, headers={
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
})
r2 = c.getresponse()
sid = r2.getheader("Mcp-Session-Id")
init_resp = json.loads(r2.read().decode("utf-8"))

notif_body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
c.request("POST", f"/mcp/{tok}", body=notif_body, headers={
    "Content-Type": "application/json",
    "Mcp-Session-Id": sid or "",
})
r3 = c.getresponse(); r3.read()

tools_body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}).encode("utf-8")
c.request("POST", f"/mcp/{tok}", body=tools_body, headers={
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "Mcp-Session-Id": sid or "",
})
r4 = c.getresponse()
tools_resp = json.loads(r4.read().decode("utf-8"))
c.close()

tools = [t["name"] for t in tools_resp.get("result", {}).get("tools", [])]
srv_name = init_resp.get("result", {}).get("serverInfo", {}).get("name")
ok = (r0.status == 404 and r1.status == 405 and r2.status == 200 and r3.status == 202 and r4.status == 200 and len(tools) >= 4)
print(f"MCP Self-Test: {'OK' if ok else 'FAIL'} | server={srv_name} | well-known={r0.status} head={r1.status} init={r2.status} notif={r3.status} tools={r4.status} ({len(tools)} шт.)")
if not ok:
    sys.exit(1)
PYEOF

printf "%s" "$GEMINI_URL" | pbcopy 2>/dev/null || true

echo "============================================================"
echo "ГОТОВО! MacBook Pro подключён к J.A.R.V.I.S. Control"
echo "------------------------------------------------------------"
echo "URL для Gemini (уже скопирован в буфер обмена):"
echo "  $GEMINI_URL"
echo ""
echo "URL для Claude / ChatGPT (Bearer-токен отдельно):"
echo "  $CLAUDE_URL"
echo "  Токен: $TOKEN"
echo "------------------------------------------------------------"
echo "Откройте в Gemini: Настройки -> Приложения / Коннекторы -> + Custom"
echo "и просто нажмите Cmd+V (вставить) -> Далее -> Подключить."
echo "============================================================"
