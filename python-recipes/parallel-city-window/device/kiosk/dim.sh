#!/bin/sh
# Sets the Touch Display 2's backlight for the time of day: full by day, low at night, in the Pi's own time zone
# (the one set in Imager, the recipient's). city-window-dim.timer runs it as root every 10 minutes.
# Change the hours or the night level here. To try a level by hand:  sudo sh ~/city-window/kiosk/dim.sh 40
NIGHT_FROM=22 NIGHT_TO=7 NIGHT_PCT=20
H=$(date +%-H)
if [ -n "${1:-}" ]; then PCT=$1
elif [ "$H" -ge "$NIGHT_FROM" ] || [ "$H" -lt "$NIGHT_TO" ]; then PCT=$NIGHT_PCT
else PCT=100
fi
for B in /sys/class/backlight/*; do
  [ -w "$B/brightness" ] || continue
  MAX=$(cat "$B/max_brightness"); V=$((MAX * PCT / 100)); [ "$V" -lt 1 ] && V=1
  echo "$V" > "$B/brightness"
done
