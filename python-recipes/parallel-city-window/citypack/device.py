"""Export a pack for the display: python3 -m citypack.device configs/<city>.json [--hosted | --url https://.../board.json]
--hosted bakes in the gift's hosted board URL (python3 -m citypack.hosting add gifts/<CODE>.json first), so the frame
keeps its board fresh, and a token that lets the frame save its preferences ("more of", "less of") for the next update.
The bundle holds that token: device/dist/ stays out of git.

Writes device/dist/<slug>/ with:
  index.html   one self-contained page (engine, styles, fonts and the pack inlined) that runs offline in a kiosk browser
  pack.json    the same pack on its own, for a server to refresh later
  gift.json    the config it was made from
  kiosk/       Raspberry Pi setup (Pi 5 + Touch Display 2): turn the panel landscape, Chromium full screen at login,
               no screen blanking, dim at night
Copy the folder to the Pi (scp or a USB stick) and run kiosk/setup-pi.sh once. index.html also opens in any browser."""
import argparse, base64, json, pathlib, re, shutil, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
FONTS = "https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,700;12..96,800&family=Inter:wght@400;500;600;700&family=Martian+Mono:wght@400;600&display=swap"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}


def inline_fonts():
    """Fetch the latin subsets of the screen's fonts and inline them, so the display needs no internet to look right.
    Google Fonts sends WOFF2 files only to current browsers, hence the browser User-Agent."""
    css = urllib.request.urlopen(urllib.request.Request(FONTS, headers=UA), timeout=30).read().decode()
    out = []
    for block in re.findall(r"/\* latin \*/\s*(@font-face\s*{[^}]+})", css):
        url = re.search(r"url\((https://[^)]+)\)", block).group(1)
        data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
        out.append(block.replace(url, "data:font/woff2;base64," + base64.b64encode(data).decode()))
    return "\n".join(out)


def script_json(value):
    """Keep researched text in the JSON literal even if it contains a closing script tag."""
    return json.dumps(value).replace("<", "\\u003c")


def export(cfg, url=None, prefs=None):
    slug = cfg["slug"]
    pack = json.loads((ROOT / "packs" / slug / "pack.json").read_text())
    pack["giverTz"] = cfg.get("giver", {}).get("tz")
    out = ROOT / "device" / "dist" / slug
    out.mkdir(parents=True, exist_ok=True)
    tpl = (ROOT / "device" / "player.html").read_text()
    html = (tpl.replace("__FONTS__", inline_fonts())
               .replace("__CSS__", (ROOT / "screen" / "city-window.css").read_text())
               .replace("__ENGINE__", (ROOT / "screen" / "city-window.js").read_text())
               .replace("__PACK_URL__", script_json(url))
               .replace("__PREFS__", script_json(prefs))
               .replace("__PACK__", script_json(pack)))
    (out / "index.html").write_text(html)
    (out / "pack.json").write_text(json.dumps(pack))
    (out / "gift.json").write_text(json.dumps(cfg, indent=2))
    shutil.copytree(ROOT / "device" / "kiosk", out / "kiosk", dirs_exist_ok=True)
    print(f"frame bundle: {out} ({len(html) / 1e6:.1f} MB index.html)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--url", default=None, help="where the frame can fetch a refreshed board.json")
    ap.add_argument("--hosted", action="store_true", help="use the gift's hosted board (citypack.hosting)")
    a = ap.parse_args()
    from .run import load
    url, prefs = a.url, None
    if a.hosted:
        from .hosting import find, prefs_access
        code = pathlib.Path(a.config).stem
        base, files = find(code)
        url = files.get("board.json") or sys.exit(f"{code} is not hosted yet: python3 -m citypack.hosting add {a.config}")
        prefs = prefs_access(base, url)
    export(load(a.config), url, prefs)
