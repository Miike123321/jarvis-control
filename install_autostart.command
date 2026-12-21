#!/bin/zsh
set -eu

PLIST="$HOME/Library/LaunchAgents/local.jarvis.control.plist"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LAUNCHER="$(dirname "$SCRIPT_DIR")/J.A.R.V.I.S.command"
UID_NUM="$(id -u)"

mkdir -p "$HOME/Library/LaunchAgents"

cat > "$PLIST" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>local.jarvis.control</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>-lc</string>
    <string>${LAUNCHER}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>/tmp/jarvis-control.out.log</string>
  <key>StandardErrorPath</key>
  <string>/tmp/jarvis-control.err.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$UID_NUM/local.jarvis.control" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$PLIST"
echo "Autostart installed and loaded: $PLIST"
