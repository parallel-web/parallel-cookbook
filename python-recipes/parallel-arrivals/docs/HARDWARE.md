# Building one display

A Raspberry Pi 5 and the 7 in Raspberry Pi Touch Display 2, in a printed case. You don't need to solder. The only
tool is a small Phillips screwdriver.

## Parts

| Part | Pick | About (USD, late 2026) | Notes |
| --- | --- | --- | --- |
| Computer | Raspberry Pi 5, 4 or 8 GB | $60 to $80 | Starter kits often include the power supply and a card |
| Screen | Raspberry Pi Touch Display 2, 7 in | $60 | One ribbon cable for picture and touch, and a short power lead to the Pi's pins. The box has both ribbon cables and the screws |
| Power supply | Official Raspberry Pi 27 W USB-C (5.1 V, 5 A), **with the plug for the country the display will live in** | $12 | Takes any mains voltage, so only the plug shape matters |
| Memory card | 32 GB or more, A2-rated microSD | $10 | Holds the operating system and the page |
| Cooling | Raspberry Pi Active Cooler | $10 | Fits inside the case. Get one: with no cooler, the first build sat at 66 to 68 °C on an open desk, and about 80 °C in the closed case with only a small heatsink. The fan from the official Pi 5 case has no mount in this printed case |
| Case | Printed, see [The case](#the-case) | cost of the print | |
| Optional | Raspberry Pi 5 RTC battery | $5 | Keeps the time through a power cut when there's no Wi-Fi |

In the US: Central Computers, Micro Center, Adafruit, CanaKit or Amazon (check the price: the Touch Display 2 is about
$60 from authorised sellers). In Australia: Core Electronics or Little Bird.

**Use this screen, not a small HDMI one.** We first tried a 7 in HDMI touchscreen and hit three problems in one
evening:
- Powered from the Pi's USB on a 3 A supply, it browned the Pi out.
- The picture kept dropping to "no signal" or red lines through the micro-HDMI adapter in its box, while the same
  screen worked from a laptop.
- Touch needed the right one of two USB sockets.

The Touch Display 2 connects with one ribbon cable, gets its power from the Pi's pins, and the Pi drives it
directly, so none of that applies. The Pi Zero and Zero 2 W won't work: they're too slow for the page.

## Put it together

1. **Card first.** On your laptop, open [Raspberry Pi Imager](https://www.raspberrypi.com/software/). Choose
   Raspberry Pi 5, then **Raspberry Pi OS (64-bit)**, the desktop version, not Lite, then the card. In the settings:
   - hostname `arrivals`
   - a username and a strong password (write them down)
   - your Wi-Fi
   - the time zone where the display will live
   - SSH on, with password login

   Skip the rest. Write the card, about 10 minutes, and eject it.
2. **Cooling.** For the Active Cooler: peel the film off its thermal pads, push its two spring pins through the holes
   beside the processor, and plug its fan lead into the socket marked FAN. For heatsinks: one goes on the large shiny
   square near the HDMI ports (the processor), the other on the black chip with the raspberry logo near the USB
   ports (RP1). Leave the small silver square beside the pin header bare. It's the Wi-Fi module.
3. **Ribbon cable.** Use the cable whose ends differ (22-way to 15-way). The 15-to-15 one is for older Pis.
   - **On the back of the screen:** lift the connector's clips, slide in the wide end with the metal contacts facing
     up (away from the screen), and push the clips down.
   - **On the Pi:** lift the latch on the connector marked **CAM/DISP 1**. Slide in the narrow end with the metal
     contacts facing the Ethernet and USB ports, and push the latch down.

   Ribbon cables crease easily, so don't fold them sharply.
4. **Power for the screen.** The short lead with three holes at one end:
   - The single plug goes into the socket marked **J1** on the screen.
   - The three-hole end goes onto the Pi's pin header: outer row, at the end farthest from the USB ports
     (pins 2, 4 and 6).
   - **Red sits on pin 2, which is 5 V. Black sits on pin 6, which is ground.** Check this one twice.
5. **Mount.** Screw the Pi onto the four posts on the back of the screen with the M2.5 screws from the box. Don't
   pinch the ribbon.
6. **Card in, power last.** Slide the card into the slot under the Pi, label facing away from the board, until it
   stops. Then plug in the USB-C power.

## First start

- **Leave it alone for 5 minutes.** The screen starts **sideways** (the panel is portrait), which is normal. The
  setup below turns it. The Pi sets itself up from your Imager settings and may restart once by itself.
- **Don't restart it or pull the plug during this first start.** Cutting that setup short left us with a card that
  wouldn't join Wi-Fi, and we had to write it again.
- Check it has finished, from your laptop:
  ```bash
  ssh <user>@arrivals.local "cloud-init status --wait"
  ```
  The first time, type `yes`, then the Pi's password. Wait for `status: done`. It can report "done" with an error
  code if there were warnings, so don't chain other commands after it with `&&`.
- Writing a card again gives the Pi a new SSH key. If SSH then warns that the host identification has changed, run
  `ssh-keygen -R arrivals.local` and try again.
- **Link your laptop to the Pi once**, so later commands don't keep asking for the password:
  ```bash
  ssh-copy-id <user>@arrivals.local
  ```
  Use the username you set in Imager. If you've forgotten it, open Terminal on the Pi's own screen: the prompt starts
  with it (`<user>@arrivals`). A wrong username gives "Permission denied" even with the right password. The setup
  below still asks for the password once, for `sudo`.

## Put the board on it

On your laptop, from the recipe folder, once the city's pack is made (see the README):

```bash
python3 -m citypack.device configs/<city>.json
scp -r device/dist/<city> <user>@arrivals.local:~/
ssh -t <user>@arrivals.local "cd ~/<city> && bash kiosk/setup-pi.sh 90 && sudo reboot"
```

The setup copies the page to `~/arrivals` and sets up what runs at login:
- `kiosk/start.sh` turns the panel landscape, opens the page full screen in Chromium, and reopens it if it ever
  closes.
- It keeps the screen awake.
- A timer dims the backlight from 10 pm to 7 am, in the Pi's time zone.

If the board comes up upside down, run the same `ssh` line with `270` instead of `90`. The first build needed `270`
on the desk. Check again once it's in the case.

The December 2026 Raspberry Pi OS image came without Chromium, so the setup installed it (190 MB, about two minutes).

Add `--hosted` to the first command to point the page at its board on your hosting, so it stays current over Wi-Fi:
the weather every three hours, everything else each morning. Host it first (see "Keep it fresh" in the README).
Without `--hosted`, the display keeps the board it shipped with, and its clocks, sky and open/closed signs still follow
the real time.

A new version of the page goes on the same way: build, copy the folder, run the setup again.

## Day-one checks

On the first Touch Display 2 build (December 2026, on the desk, before the case): the board filled the screen,
touch followed the rotation, `swayidle` wasn't running, dimming worked, and the 27 W supply was detected
(`throttled=0x0`). The temperature reached 68 °C with no cooler, so fit the Active Cooler. Run these on every build:

- **The right way up, and touch lands where you tap.** The rotation is applied the way the desktop's own Screen
  Configuration does it, so touch should turn with the picture. If it doesn't, say so.
- **Tap board rows.** They're about 5 mm tall. If you often hit the wrong row, the page can switch to fewer, taller
  rows.
- **It stays on.** Leave it untouched for 15 minutes. Also check
  `ssh <user>@arrivals.local "pgrep -a swayidle"` prints nothing.
- **Dimming works.** `ssh -t <user>@arrivals.local "sudo sh ~/arrivals/kiosk/dim.sh 40"` should visibly dim the
  screen, and `... dim.sh 100` brings it back.
- **Heat and power, once it's in its case.** `vcgencmd measure_temp` should stay under about 70 °C, and
  `vcgencmd get_throttled` should say `throttled=0x0`. The Pi slows itself down at 85 °C. Without a fan, the first build
  ran at about 80 °C in the closed case.

## Before it leaves your hands

- Leave it on for two days. It should still be animating, and the clock should still be right.
- Pull the plug and put it back. It should come back to the board on its own.
- **Their Wi-Fi.** Ask for their network name and password and add it now. The Pi keeps your network too:
  ```bash
  sudo nmcli connection add type wifi con-name theirs ssid "<their network>" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "<password>"
  ```
  Without Wi-Fi the display still runs, but the board stays as it was when you gave it. The clocks are only right if
  it hasn't lost power, or if it has the RTC battery.
- **Fixing it from far away.** Turn on Raspberry Pi Connect (free, signed in with a Raspberry Pi ID). Once the
  display is at their place, you can see its screen and open a terminal on it from your browser.

## If something's off

| What you see | What to do |
| --- | --- |
| The screen stays black | Check the ribbon at both ends: contacts facing the right way, and both latches pushed down. Check the power lead, red on pin 2 and black on pin 6. The screen can take up to a minute to come on |
| It's sideways or upside down | Run the setup again with the other number (`90` or `270`). Or, without the password: `echo 270 > ~/arrivals/kiosk/rotate`, then `WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/$(id -u) wlr-randr --output DSI-2 --transform 270` (the output can be `DSI-1`; `wlr-randr` lists it) |
| Touch lands in the wrong place | Rotate only with the setup or the desktop's Screen Configuration, never in `cmdline.txt`, which turns the picture but not touch |
| Your laptop can't find `arrivals.local` | Check the Wi-Fi name and password in Imager (capitals matter), and that your laptop is on the same network. A VPN can hide it |
| The Pi switches itself off (red light) or warns about power | Use the official 27 W supply |
| You want the desktop back | `sed -i '/arrivals/d' ~/.config/labwc/autostart` and restart |

## The case

[Iain White's Touch Display 2 (7") case for Raspberry Pi 5](https://www.printables.com/model/1078765-raspberry-pi-touch-display-2-7-case-for-raspberry)
is a shell around the screen and the Pi, plus a stand that holds it landscape and tilted back. People have printed
it and report a good fit, including with a Pi 5 and the Active Cooler inside.

- **Print one of each:** `Body_More_Vents.stl` (the shell, with extra vents) and `Stand.stl`. The `.step` file is
  only for changing the design.
- **Settings:** PLA works, and PETG copes with heat a little better. 0.2 mm layers, 20 to 30% infill. Print the
  shell lying on its back face with supports.
- **Assembly** uses the screws from the Touch Display 2 box.
- **The power button is hard to reach** in this case, and the display doesn't need it.
- **Licence: CC BY-NC.** It's fine for a personal gift and for linking to from a guide. For anything commercial, ask
  the designer, or use the CC BY
  [Touch Display 2 case on MakerWorld](https://makerworld.com/en/models/2658797-raspberry-pi-touch-display-2-case).
  That one needs M3 heat-set inserts and a list of specific screws.

A print service, a makerspace or anyone with a printer can make it. Leave the vents clear and keep the USB-C
socket reachable.

## Not built yet

- **Page updates from afar.** The board's data refreshes itself when hosted, but a new version of the page (new code or
  art) still means copying the folder over SSH, or with Raspberry Pi Connect.
- **Joining Wi-Fi on the spot.** There's no setup screen for a new network yet, so add theirs before you give it.
