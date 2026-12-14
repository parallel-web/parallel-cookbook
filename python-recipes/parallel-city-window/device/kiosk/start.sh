#!/usr/bin/env bash
# Starts the frame: turns the portrait panel to landscape, then keeps Chromium open full screen on the City Window page.
# labwc runs this at login (setup-pi.sh adds it to ~/.config/labwc/autostart). To try it over SSH while the desktop is up:
#   bash ~/city-window/kiosk/start.sh
set -u
DEST="$(cd "$(dirname "$0")/.." && pwd)"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

# One copy at a time (the autostart one, or one started by hand).
exec 9>"$XDG_RUNTIME_DIR/city-window.lock"
flock -n 9 || { echo "The frame is already running."; exit 0; }

# Which way to turn the panel: $CITY_WINDOW_ROTATE, else kiosk/rotate (written by setup-pi.sh), else the desktop's own
# Screen Configuration choice (kanshi), else 90.
KANSHI="$(awk '/transform/{for (i = 1; i < NF; i++) if ($i == "transform") { print $(i + 1); exit }}' "$HOME/.config/kanshi/config" 2>/dev/null)"
ROTATE="${CITY_WINDOW_ROTATE:-$(cat "$DEST/kiosk/rotate" 2>/dev/null || true)}"
ROTATE="${ROTATE:-${KANSHI:-90}}"

# The Touch Display 2 is a DSI output that starts portrait. Turn it unless kanshi already has. Touch follows the turn.
OUT=""
for _ in $(seq 1 30); do
  OUT="$(wlr-randr 2>/dev/null | awk '/^DSI-/{print $1; exit}')"
  [ -n "$OUT" ] && break
  sleep 0.5
done
if [ -n "$OUT" ]; then
  NOW="$(wlr-randr | awk -v o="$OUT" '$1 == o {f = 1; next} f && /^[^ ]/ {f = 0} f && /Transform:/ {print $2; exit}')"
  if [ "$NOW" = "normal" ] && [ "$ROTATE" != "normal" ]; then wlr-randr --output "$OUT" --transform "$ROTATE"; fi
else
  echo "No DSI screen found (wlr-randr); leaving the screen as it is."
fi

CHROME="$(command -v chromium || command -v chromium-browser)"
FLAGS=(--ozone-platform=wayland --kiosk --noerrdialogs --disable-infobars --password-store=basic
       --touch-events=enabled --disable-pinch --overscroll-history-navigation=0 --no-first-run
       --disable-session-crashed-bubble --disable-features=Translate --check-for-update-interval=31536000)
PREFS="$HOME/.config/chromium/Default/Preferences"

# Keep it open: if Chromium exits or crashes, open it again on the same page. To load a new index.html, close it:
#   pkill -f "[c]hromium.*city-window/index.html"
while true; do
  # a crash leaves a "restore pages?" prompt for next time; mark the last exit as clean
  [ -f "$PREFS" ] && sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PREFS"
  "$CHROME" "${FLAGS[@]}" "file://$DEST/index.html"
  sleep 3
done
