#!/usr/bin/env bash
# Launch Chromium in fullscreen kiosk mode pointing at the local llm.asm OS shell.
# Add to ~/.config/wayfire.ini or ~/.config/lxsession/LXDE-pi/autostart on Raspberry Pi OS.
set -euo pipefail
URL="${1:-http://127.0.0.1:8088}"
BROWSER="$(command -v chromium-browser || command -v chromium || true)"
if [[ -z "$BROWSER" ]]; then
    echo "Chromium not installed. Run: sudo apt-get install -y chromium" >&2
    exit 2
fi
exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --incognito "$URL"
