"""Hosting (optional): keep each display's board fresh on Vercel, for the display to pull.

Everything lives in Vercel Blob under g/<CODE>-<token>/ (the random token keeps the paths unguessable):
  gift.json    the gift's full config: its own file plus its city's settings
  board.json   what the display pulls every 15 minutes: the board data, with photos as Blob URLs (the art stays on
               the device)
  state.json   the job's memory: their own question's answer (reused for a day), photo URLs, where home is
  prefs.json   what the display asked for ("more of", "less of", which interests show), written by the display itself
               with a token that can write only this one small JSON file (prefs_access)
  p/<key>.jpg  card photos
and, shared by every gift in a city, city/<city>.json: that day's researched list for the city.

api/refresh.py runs refresh_all() every hour (the cron in vercel.json). Each gift gets the weather every three hours
(one Responses API call) and its whole board once a day, in the morning where the city is, or at the next run after its
display saves new preferences (a board with its own "more of" or "less of" gets its own city research): the city's list (one
Responses API call per city per day, made by the first gift there and reused by the rest), Places for distances, one
Responses API call for the giver's own words, Flights, Images for new cards (see data.py).

A gift is any config: gifts/<CODE>.json or configs/<city>.json. Its file name is its code.

Commands (need BLOB_READ_WRITE_TOKEN from `vercel env pull .env.local`, and PARALLEL_API_KEY):
  python3 -m citypack.hosting add gifts/<CODE>.json   host a gift (after citypack.run): upload its board, print its URL
  python3 -m citypack.hosting url <CODE>               the board URL the display pulls
  python3 -m citypack.hosting refresh [--full]         what the hourly job does
"""
import base64, datetime as dt, hashlib, hmac, io, json, os, pathlib, secrets, sys, tempfile, time
from zoneinfo import ZoneInfo

from PIL import Image
from vercel.blob.sync import put_blob, get_blob, query_blobs, delete_blob
from . import data as D

ROOT = pathlib.Path(__file__).resolve().parents[1]

MORNING = 5  # local hour after which a gift's board is researched again for the day
WEATHER_EVERY = dt.timedelta(hours=3)


def _put_json(path, obj, max_age=60):
    return put_blob(path, json.dumps(obj, ensure_ascii=False).encode(), access="public", content_type="application/json",
                    allow_overwrite=True, cache_control_max_age=max_age).url


def _get_json(url):
    return json.loads(get_blob(url, access="public").body) if url else None


def _blobs(prefix):
    return {b.pathname: b.url for b in query_blobs(prefix=prefix)}


def _jpeg(path, w=560):
    im = Image.open(path).convert("RGB")
    if im.size[0] > w:
        im = im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "JPEG", quality=80, optimize=True)
    return b.getvalue()


def _code(base):
    return base.split("/", 1)[1].rsplit("-", 1)[0]


class BlobStore:
    """City lists in Vercel Blob, so every gift in a city shares one research run a day (data.city_list)."""
    def get(self, key):
        path = f"city/{key}.json"
        return _get_json(_blobs(path).get(path))

    def put(self, key, value):
        _put_json(f"city/{key}.json", value, max_age=60)


def prefs_access(base, board_url, years=10):
    """What a display needs to save its preferences: a Blob client token that can write only <base>/prefs.json (JSON,
    8 KB at most, overwriting itself), the same signed token @vercel/blob's generateClientTokenFromReadWriteToken makes.
    The display keeps it, like the board URL; nothing else in the store can be written with it."""
    rw = os.environ["BLOB_READ_WRITE_TOKEN"]
    path = f"{base}/prefs.json"
    payload = base64.b64encode(json.dumps({"pathname": path, "allowedContentTypes": ["application/json"], "maximumSizeInBytes": 8192,
                                           "addRandomSuffix": False, "allowOverwrite": True, "cacheControlMaxAge": 60,
                                           "validUntil": int((time.time() + years * 365 * 86400) * 1000)}, separators=(",", ":")).encode()).decode()
    sig = hmac.new(rw.encode(), payload.encode(), hashlib.sha256).hexdigest()
    token = f"vercel_blob_client_{rw.split('_')[3]}_" + base64.b64encode(f"{sig}.{payload}".encode()).decode()
    return {"path": path, "url": board_url.rsplit("/", 1)[0] + "/prefs.json", "token": token}


def with_prefs(cfg, prefs):
    """The gift's config with what its display asked for: which interests show, and more of / less of for the research."""
    if not prefs:
        return cfg
    blocks = [b for b in prefs.get("blocks") or [] if b in D.SECTIONS]
    board = {**(cfg.get("board") or {}), "more": D.words(prefs.get("more")), "less": D.words(prefs.get("less")), "prefs_at": prefs.get("at")}
    if blocks:
        board["blocks"] = blocks
    return {**cfg, "board": board}


def due_full(state, now):
    """The whole board is redone once a day, after MORNING where the city is (or if a day was missed)."""
    if not state.get("full_at"):
        return True
    last = dt.datetime.fromisoformat(state["full_at"])
    if now - last >= dt.timedelta(hours=26):
        return True
    tz = ZoneInfo(state.get("tz") or "UTC")
    local = now.astimezone(tz)
    return local.date() > last.astimezone(tz).date() and local.hour >= MORNING


def full(cfg, base, state, now, d=None):
    """Research the whole board (data step) and upload it. `d` is a local pack folder to reuse (its research cache and
    photos); without one, a temporary folder is seeded from the hosted state so nothing hosted is fetched twice."""
    if d is None:
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "photos").mkdir()
            (d / "research_cache.json").write_text(json.dumps(state.get("research") or {}))
            for k, v in (state.get("photos") or {}).items():  # already hosted: skip Images for it
                (d / "photos" / f"{k}.jpg").touch()
                (d / "photos" / f"{k}.json").write_text(json.dumps({"credit": v.get("credit", "")}))
            return full(cfg, base, state, now, d)
    known = state.get("photos") or {}
    data = D.run(cfg, d, force=True, city_store=BlobStore())
    photos = {}
    for k, v in data["photos"].items():
        if k in known:
            photos[k] = known[k]
            continue
        url = put_blob(f"{base}/p/{k}.jpg", _jpeg(d / v["file"]), access="public", content_type="image/jpeg", allow_overwrite=True).url
        photos[k] = {"url": url, "credit": v.get("credit", "")}
    stale = [v["url"] for k, v in known.items() if k not in photos]
    board = {**data, "photos": {k: {"src": v["url"], "credit": v["credit"]} for k, v in photos.items()}}
    rc = d / "research_cache.json"
    new_state = {"full_at": now.isoformat(), "weather_at": now.isoformat(), "tz": data["tz"], "where": cfg["home"]["query"],
                 "research": json.loads(rc.read_text()) if rc.exists() else {}, "photos": photos, "prefs_at": (cfg.get("board") or {}).get("prefs_at")}
    url = _put_json(f"{base}/board.json", board)
    _put_json(f"{base}/state.json", new_state, max_age=60)
    if stale:
        delete_blob(stale)
    return url, board


def weather_only(base, board_url, state, now):
    """Between full refreshes: the weather, every WEATHER_EVERY (one Responses API call)."""
    last = state.get("weather_at") or state.get("full_at")
    if not board_url or not state.get("where") or (last and now - dt.datetime.fromisoformat(last) < WEATHER_EVERY):
        return "kept"
    wx = D.weather(state["where"])
    board = _get_json(board_url)
    board["weather"].update({"temp": round(wx["temp"]), "unit": wx["unit"], "sky": wx["sky"], "wind": wx["wind"], "tomorrow": wx["tomorrow"]})
    board["captured"] = now.astimezone(ZoneInfo(state["tz"])).isoformat()
    _put_json(f"{base}/board.json", board)
    _put_json(f"{base}/state.json", {**state, "weather_at": now.isoformat()}, max_age=60)
    return f"weather {board['weather']['temp']}°{board['weather']['unit']} {board['weather']['sky']}"


def refresh_all(budget=180, force_full=False):
    """The hourly job: every hosted gift, one at a time; one that fails is tried again next hour without stopping the
    others. No new full refresh starts after `budget` seconds (it waits for the next hour): one can take the city
    list's 600 s plus photos, and a Vercel run stops at 800 s."""
    t0, now = time.time(), dt.datetime.now(dt.timezone.utc)
    blobs = _blobs("g/")
    out = []
    for gp in sorted(p for p in blobs if p.endswith("/gift.json")):
        base = gp.rsplit("/", 1)[0]
        try:
            state = _get_json(blobs.get(f"{base}/state.json")) or {}
            prefs = _get_json(blobs.get(f"{base}/prefs.json"))
            asked = bool(prefs and (prefs.get("at") or "") > (state.get("prefs_at") or ""))  # the display saved new preferences
            if force_full or asked or due_full(state, now) or f"{base}/board.json" not in blobs:
                if time.time() - t0 > budget:
                    out.append({"gift": _code(base), "did": "full refresh waits for the next run"}); continue
                full(with_prefs(_get_json(blobs[gp]), prefs), base, state, now)
                out.append({"gift": _code(base), "did": f"full{' (new preferences)' if asked else ''} ({time.time() - t0:.0f}s)"})
            else:
                out.append({"gift": _code(base), "did": weather_only(base, blobs.get(f"{base}/board.json"), state, now)})
        except Exception as e:  # noqa: BLE001
            out.append({"gift": _code(base), "did": f"failed: {type(e).__name__}: {e}"[:300]})
    return out


def find(code):
    """A hosted gift's folder and files, by its code."""
    blobs = _blobs(f"g/{code}-")
    # A prefix query for "sam" also lists "sam-london". Only reuse the exact gift.
    bases = [p.removesuffix("/gift.json") for p in blobs if p.endswith("/gift.json") and _code(p) == code]
    if not bases:
        return None, {}
    if len(bases) > 1:
        raise ValueError(f"Multiple hosted folders for {code}. Check the Blob store before updating this gift.")
    base = bases[0]
    return base, {p.rsplit("/", 1)[1]: u for p, u in blobs.items() if p.startswith(base + "/") and "/p/" not in p}


def board_url(code):
    base, files = find(code)
    return files.get("board.json")


def add(path):
    """Host a gift made with citypack.run: upload its config, research and upload its board (reusing the local pack's
    research and photos), and print the URL the display pulls. Adding it again keeps the same URL."""
    from .run import load
    cfg = load(path)
    code = pathlib.Path(path).stem
    base, files = find(code)
    base = base or f"g/{code}-{secrets.token_hex(8)}"
    state = _get_json(files.get("state.json")) or {}
    _put_json(f"{base}/gift.json", cfg, max_age=60)
    local = ROOT / "packs" / cfg["slug"]
    url, board = full(with_prefs(cfg, _get_json(files.get("prefs.json"))), base, state, dt.datetime.now(dt.timezone.utc), d=local if local.exists() else None)
    print(f"hosted {code}: {len(board['places'])} places, {len(board['events'])} events, {len(board['news'])} news, weather {board['weather']['sky']}")
    print(url)
    return url


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "add" and len(sys.argv) > 2:
        add(sys.argv[2])
    elif cmd == "url" and len(sys.argv) > 2:
        print(board_url(sys.argv[2]) or f"{sys.argv[2]} is not hosted")
    elif cmd == "refresh":
        print(json.dumps(refresh_all(force_full="--full" in sys.argv), indent=1, ensure_ascii=False))
    else:
        print(__doc__)
