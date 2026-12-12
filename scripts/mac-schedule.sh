#!/bin/bash
# Run the price check every hour on a Mac, using launchd.
#   ./scripts/mac-schedule.sh            install / update the hourly job
#   ./scripts/mac-schedule.sh uninstall  remove it
# Logs: data/check.log. If the Mac is asleep, launchd runs the missed check on wake.
set -euo pipefail

LABEL="com.cheapflights.check"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PY="$REPO/.venv/bin/python"

if [[ "${1:-}" == "uninstall" ]]; then
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed hourly check."
  exit 0
fi

[[ -x "$PY" ]] || { echo "No virtualenv found. Run first: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
mkdir -p "$REPO/data" "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string><string>-m</string><string>cheapflights</string><string>check</string>
  </array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>StartInterval</key><integer>3600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$REPO/data/check.log</string>
  <key>StandardErrorPath</key><string>$REPO/data/check.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Hourly check installed. First run is happening now; watch it with:"
echo "  tail -f \"$REPO/data/check.log\""
