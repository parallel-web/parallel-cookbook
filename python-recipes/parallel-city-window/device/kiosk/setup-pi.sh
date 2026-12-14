#!/usr/bin/env bash
# One-time setup on a Raspberry Pi 5 with the Raspberry Pi Touch Display 2 (Raspberry Pi OS desktop, Trixie, labwc).
# Run from the copied bundle folder:  bash kiosk/setup-pi.sh [90|270]
#   90 or 270 is which way to turn the portrait panel to landscape in its case (default 90; if the picture comes up
#   upside down, run it again with the other one). Rotating in Screen Configuration instead also works.
# It copies the bundle to ~/city-window, opens the City Window page full screen at login (kiosk/start.sh), keeps the screen
# on, and dims the backlight at night (kiosk/dim.sh). If the bundle has a PACK_URL, the page refreshes board data itself.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/city-window"
ROTATE="${1:-90}"

echo "Copying the frame bundle to $DEST"
mkdir -p "$DEST"
[ "$HERE" = "$DEST" ] || cp -R "$HERE"/. "$DEST"/
echo "$ROTATE" > "$DEST/kiosk/rotate"

echo "Checking Chromium and wlr-randr (both come with the desktop image)"
command -v chromium >/dev/null && command -v wlr-randr >/dev/null || { sudo apt-get update -y && sudo apt-get install -y chromium wlr-randr; }

echo "Keeping the screen awake"
sudo raspi-config nonint do_blanking 1 || true
AUTO="$HOME/.config/labwc/autostart"
mkdir -p "$(dirname "$AUTO")" && touch "$AUTO"
sed -i '/swayidle/d' "$AUTO"   # on labwc, screen blanking is a swayidle line in this file
grep -qs swayidle /etc/xdg/labwc/autostart && echo "  Note: /etc/xdg/labwc/autostart starts swayidle; the page also asks Chromium to keep the screen on." || true

echo "Starting the frame at login"
sed -i '/city-window/d' "$AUTO"   # drop the line from any earlier setup
echo "bash $DEST/kiosk/start.sh &" >> "$AUTO"

echo "Dimming the screen at night (10 pm to 7 am, Pi time; change it in kiosk/dim.sh)"
# The timer runs as root. Install a root-owned copy outside the kiosk user's writable bundle.
sudo install -D -o root -g root -m 0755 "$DEST/kiosk/dim.sh" /usr/local/lib/city-window/dim.sh
sudo tee /etc/systemd/system/city-window-dim.service >/dev/null <<UNIT
[Unit]
Description=City Window: set the screen brightness for the time of day
[Service]
Type=oneshot
ExecStart=/bin/sh /usr/local/lib/city-window/dim.sh
UNIT
sudo tee /etc/systemd/system/city-window-dim.timer >/dev/null <<UNIT
[Unit]
Description=City Window: check the screen brightness every 10 minutes
[Timer]
OnBootSec=1min
OnCalendar=*:0/10
[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now city-window-dim.timer

echo "Done. Reboot to start the frame:  sudo reboot"
