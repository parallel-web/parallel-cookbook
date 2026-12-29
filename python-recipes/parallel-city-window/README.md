# City Window

A 7-inch display that shows someone far away your city: its skyline under the real sky, its own trains and buses, and
an airport-style board of what's open, new and on near you, kept fresh by Parallel. It runs on a Raspberry Pi 5 with
the Raspberry Pi Touch Display 2, in a 3D-printed case.

![The City Window board for Sydney](docs/screenshot.png)

<img width="3520" height="1980" alt="IMG_8979" src="https://github.com/user-attachments/assets/f61c11d6-257b-41b2-9af0-cdb7bf60c2da" />


## What it shows

Everything on the board comes from [Parallel](https://parallel.ai) APIs:

- **Responses API** finds what's most worth knowing in the city today, as one ranked list per city per day, shared by
  every display there. It also reads the weather and answers the sender's own ask ("parks and markets for a slow
  Sunday").
- **Places API** measures every place on the list from home, so far ones drop off, and supplies hours, walk times and
  the coffee nearby.
- **Flights API** finds the cheapest flight to visit on the next two weekends.
- **Images API** finds a reference photo of the skyline view, real photos of the city's train, bus and buildings,
  and a photo for each card.
- **Task API** sets up a new city from a neighborhood and a city name, and researches the buildings you can tap.

Gemini draws the skyline once per city and marks where each building sits. The sky, time of day, weather animation,
sunrise, sunset and both clocks are worked out on the device. Tap any row, building, vehicle or the plane for more.

## Hardware

| Part | About | Notes |
| --- | --- | --- |
| Raspberry Pi 5, 4 or 8 GB | $60–80 | |
| Raspberry Pi Touch Display 2, 7" (720×1280, DSI) | $60 | One ribbon cable for picture and touch, and power from the Pi's pins. A small HDMI screen needs an adapter and USB power, and gave us dropouts |
| Official Raspberry Pi 27 W USB-C power supply | $12 | With the plug for the country the display will live in; it takes any mains voltage |
| 32 GB A2 microSD card | $10 | |
| Raspberry Pi Active Cooler | $10 | With only a small heatsink, the first build ran at about 80 °C in the closed case. The Pi slows itself down at 85 °C |
| Printed case | | [Iain White's Touch Display 2 case](https://www.printables.com/model/1078765-raspberry-pi-touch-display-2-7-case-for-raspberry) (CC BY-NC, not included here): `Body_More_Vents.stl` and `Stand.stl`, PLA or PETG, 0.2 mm layers, with supports |
| Optional: Raspberry Pi 5 RTC battery | $5 | Keeps the clock right through a power cut with no Wi-Fi |

About $150 plus the print. No soldering; the only tool is a small Phillips screwdriver. See
[Put it on a Pi](#put-it-on-a-pi).

## Architecture

```text
configs/<city>.json ──citypack.run──▶ packs/<city>/
  art         once per city   Images: skyline photo ─▶ Gemini: poster drawing ─▶ cut-out city; train and bus sprites
  landmarks   once per city   Task: the buildings in view ─▶ Gemini: where each sits ─▶ Task per building ─▶ Images
  data        each day        Responses: city list, weather, their ask ─▶ Places: distance from home ─▶ Flights, Images
  pack        each build      pack.json, images inlined

citypack.device ──▶ device/dist/<city>/index.html ──scp──▶ Raspberry Pi: Chromium full screen at login
                    (one file: screen, fonts and pack; runs offline)

Optional, to keep it fresh:
citypack.hosting add ──▶ Vercel Blob: board.json ◀── api/refresh.py, hourly Vercel Cron
                                          └──────▶ the display pulls it every 15 minutes
```

```text
citypack/        the pipeline: setup, art, landmarks, data, pack, device bundle, hosting
screen/          the board itself (city-window.js, city-window.css), shared by every build
device/          player.html wraps the screen for the Pi; kiosk/ sets the Pi up
configs/         five example cities: Boston, Jaipur, London, Seoul, Sydney
gifts/           example.json: one person's board in a city that's already drawn
api/, public/    the optional hosting project (vercel.json)
docs/            the screenshot
```

## Quick start

From this folder, with Python 3.11 or later:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-build.txt
cp .env.example .env.local     # add PARALLEL_API_KEY and GEMINI_API_KEY
```

[Get a Parallel API key](https://platform.parallel.ai). The art and landmark steps draw with Gemini: set
`GEMINI_API_KEY`, or `GOOGLE_CLOUD_PROJECT` to use Vertex AI with your Google Cloud login.

Make a city, then open its display page in a browser:

```bash
.venv/bin/python -m citypack.run configs/sydney.json
.venv/bin/python -m citypack.device configs/sydney.json
open device/dist/sydney/index.html     # or open it in any browser
```

The first run draws the city, which takes 10 to 15 minutes. Each step caches into `packs/<city>/`, so running it
again costs nothing. `--force data` rebuilds the board with today's city list, and `--force data,research` asks for
a new list too.

To put it on a Pi, see [Put it on a Pi](#put-it-on-a-pi).

### Your own city

```bash
.venv/bin/python -m citypack.setup "Surry Hills" "Sydney"
```

One Task run writes `configs/sydney.json`: the skyline view people there know, image searches for it, whether there's
water in front, the train and bus that serve the neighborhood, and the airports visitors fly into. Read it and edit it
before the paid art step. Then set where the display will sit (`giver`) and where its owner would fly from (`visit`).
Fares appear once you set both `visit.from` and `visit.to` and a flight has a listed price.

```jsonc
{
  "slug": "sydney",                    // folder name in packs/ and device/dist/
  "city": "Sydney",
  "country": "AU",                     // ISO code; Places searches within it
  "home": { "query": "Surry Hills, Sydney", "label": "Surry Hills" },  // a neighborhood, never an address
  "skyline": { "view": "the Sydney Opera House and Harbour Bridge ... from Mrs Macquarie's Chair", "queries": ["..."], "pick": null },
  "water": true,                       // draws water with reflections in front of the city
  "transit": [{ "kind": "train", ... }, { "kind": "bus", ... }],  // drive along the street; tap for the real photo
  "visit": { "from": ["SFO"], "to": ["SYD"], "label_from": "San Francisco" },  // fares from the display's city to this one
  "giver": { "city": "San Francisco", "tz": "America/Los_Angeles" },  // where the display sits: its "your time" clock
  "processor": "core",                 // Task processor for the building research
  "board": {
    "blocks": ["coffee", "new_restaurants", "music", "comedy", "whats_on", "local_news"],  // pages on the board, in order
    "custom": { "label": "SLOW SUNDAYS", "ask": "Parks, markets and long lunches for a slow Sunday" }  // optional, in your own words
  },
  "from_name": "Alex"                  // optional: cards say "6 min walk from Alex's"
}
```

`skyline.pick` chooses a different reference photo by its number in `packs/<city>/skyline_candidates.jpg`, if the
first pick isn't the view you know. Rerun with `--force art`.

### More than one display in a city

The art is made once per city. A gift file names a drawn city with `art_from` and holds only what's personal: the
neighborhood, the blocks, a name, where the display sits. See [gifts/example.json](gifts/example.json):

```bash
.venv/bin/python -m citypack.run gifts/example.json
.venv/bin/python -m citypack.device gifts/example.json
```

`gifts/` is gitignored except for the example, because gift files hold names and neighborhoods.

## Put it on a Pi

1. **Write the card.** In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), choose Raspberry Pi 5,
   Raspberry Pi OS (64-bit) with the desktop, then the card. In its settings, set the hostname `city-window`, a username
   and password, your Wi-Fi, the time zone where the display will live, and SSH with password login.
2. **Put it together.**
   - **Cooler:** peel the film off its pads, push its two spring pins through the holes beside the processor, and plug
     its lead into FAN.
   - **Ribbon:** use the cable whose ends differ (22-way to 15-way). The wide end goes into the back of the screen,
     contacts facing away from it. The narrow end goes into **CAM/DISP 1** on the Pi, contacts facing the USB and
     Ethernet ports. Push both latches down, and don't fold the cable sharply.
   - **Screen power:** the short lead's single plug goes into **J1** on the screen. On the Pi's pin header, **red goes
     on pin 2 (5 V) and black on pin 6 (ground)**, on the outer row at the end farthest from the USB ports.
   - **Mount:** screw the Pi onto the screen's four posts with the M2.5 screws from its box, then put the card in and
     plug in power last.
3. **Let it start.** The screen comes up sideways, which is fine. Leave it for 5 minutes, and don't pull the plug: it
   sets itself up from your Imager settings and may restart once. Then link your laptop, so later commands don't ask
   for the password:

   ```bash
   ssh-copy-id <user>@city-window.local
   ```

   Use the username you set in Imager; a wrong one gives "Permission denied" even with the right password. If SSH warns
   that the host identification changed after you rewrote the card, run `ssh-keygen -R city-window.local`.
4. **Install the board.** From this folder, once the city's pack is made:

   ```bash
   .venv/bin/python -m citypack.device configs/sydney.json
   scp -r device/dist/sydney <user>@city-window.local:~/
   ssh -t <user>@city-window.local "cd ~/sydney && bash kiosk/setup-pi.sh 90 && sudo reboot"
   ```

   The setup asks for the Pi's password once, for `sudo`. It copies the page to `~/city-window`, installs Chromium if
   the image doesn't have it, opens the page full screen at login (and again if it ever closes), keeps the screen
   awake, and dims it from 10 pm to 7 am. If the board comes up upside down, run the same line with `270`; the first
   build needed `270`. Once the board is hosted, add `--hosted` to the first line to keep it fresh (see
   [Keep it fresh](#keep-it-fresh)).
5. **Check it.** Touch should land where you tap. `vcgencmd measure_temp` should stay under about 70 °C in the case,
   and `vcgencmd get_throttled` should say `throttled=0x0`.

A new version of the page goes on the same way: build, copy, run the setup again.

| If | Then |
| --- | --- |
| The screen stays black | Check the ribbon at both ends (contacts the right way, latches down) and the power lead (red on pin 2, black on pin 6). It can take a minute to come on |
| It's sideways or upside down | Run the setup again with the other number. Rotate only with the setup or the desktop's Screen Configuration, never in `cmdline.txt`, which turns the picture but not touch |
| Your laptop can't find `city-window.local` | Check the Wi-Fi name and password in Imager, and that your laptop is on the same network. A VPN can hide it |
| The red light comes on, or a power warning | Use the official 27 W supply |
| You want the desktop back | `sed -i '/city-window/d' ~/.config/labwc/autostart`, then restart |

**Before you give it away**, remove your saved Wi-Fi connection from the Pi so your password stays private. Do this
locally with a keyboard or over Ethernet, since it will end a Wi-Fi SSH session. Use `nmcli connection show` to find
your connection name. The recipient can join their own network from the desktop with a keyboard.

```bash
sudo nmcli connection delete "<your setup connection name>"
sudo nmcli --ask device wifi connect "<their network>"
```

If they want remote support, set up [Raspberry Pi Connect](https://www.raspberrypi.com/software/connect/) together.
It lets you see the screen and open a terminal. Remove your SSH key and disable SSH if they don't need remote access.

## Keep it fresh

Without hosting, a display keeps the board it shipped with. Its clocks, sky and open/closed signs still follow the
real time. With hosting, an hourly job on Vercel refreshes the weather every three hours and the whole board each
morning where the city is.

1. Create a Vercel project with this folder as its root directory, connect a **public** Blob store to it, and add
   `PARALLEL_API_KEY` and `CRON_SECRET` as environment variables. The cron in `vercel.json` calls `api/refresh.py`
   every hour. An hourly cron and an 800-second function need a Vercel Pro plan.
2. `vercel env pull .env.local` to get `BLOB_READ_WRITE_TOKEN` locally.
3. Host a display's board, then build its bundle pointing at it:

```bash
.venv/bin/python -m citypack.hosting add configs/sydney.json
.venv/bin/python -m citypack.device configs/sydney.json --hosted
```

Each board lives under `g/<name>-<random>/`. Anyone with the link can read the board and the other files in that
folder, including names, the neighborhood, preferences and cached research. Keep links private and use a neighborhood
instead of a street address. The display fetches `board.json` every 15 minutes and keeps the last one, so it
rides out Wi-Fi drops. The Parallel key never goes on the device. `--hosted`
also gives the display a token that can write only its own `prefs.json` (JSON, 8 KB at most): the settings gear on the
board lets the person who has it tick what shows and type "more of" and "less of" on a split-flap keyboard, and the
next run researches their board with those. Without hosting, the gear still changes what shows.

`python3 -m citypack.hosting refresh` runs the hourly job by hand.

## How it works

**One drawing per city.** The skyline is drawn once from a reference photo as a flat travel poster. A second
drawing with a green sky and magenta ground lets code cut out just the city, so the real sky, weather, street, water
and lit windows can be drawn around it in code. Everything that changes is data.

**One list per city per day.** The board doesn't ask about each neighborhood. One Responses API call asks what's most
worth knowing across the city today, ranked, with each item's neighborhood. Places then measures each place from home:
city-wide moments stay, anything tied to a place more than 6 km away drops off, and walk times show up to a half hour.
Every display in a city shares that one call.

**Say what to leave out.** The question names what doesn't belong on a board like this: transit and road works,
council and planning matters, crime, chain openings. That kept the list on brief better than asking for what a friend
would mention.

**A single page on the device.** `citypack.device` inlines the screen, the fonts and the pack into one `index.html`.
It runs from `file://` with no server, keeps working offline, and works out the time, sun and open/closed signs
itself. The Pi starts Chromium on it at login and reopens it if it ever closes.

**Cost.** A new city is up to about $0.25 of Parallel calls (setup, building research, image searches) plus about
$0.20 of Gemini. A day's board is one Responses call at medium effort per city ($0.05), about 25 to 50 Places
lookups (kept for a month), 4 Flights searches, up to about 20 image searches for new cards, and a weather call at low
effort (eight a day when hosted). Expect roughly $0.10 to $0.40 a day per display, most of it on the first day. See
[Parallel pricing](https://docs.parallel.ai/getting-started/pricing).

`CITY_EFFORT` in `citypack/data.py` sets the effort for the city list. `high` researches deeper, for five times the
price and about three times the wait.

## Credits

The skyline search prefers sources that often offer free licenses. It cannot verify permission for any specific
photo. Check the license and attribution requirements before using or sharing the images or drawings. You can find
the source links in `packs/<city>/art.json`, `landmarks.json` and `photos/*.json`. The screenshot's drawing starts from
[a CC0 photo by Wyncliffe](https://commons.wikimedia.org/wiki/File:Sydney_%E2%80%94_Opera_House_and_Harbour_Bridge.jpg).
Fonts: Bricolage Grotesque, Inter and Martian Mono (SIL Open Font License), fetched from Google Fonts when you build a
bundle. The case design is Iain White's, linked above and not redistributed here.

## License

MIT
