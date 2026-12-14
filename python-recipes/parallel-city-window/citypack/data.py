"""Data step: everything on the board, from Parallel.

One research run per city per day, shared by every board in that city: the Responses API (medium effort) asks what's
most worth knowing in the city right now, ranked. Places then measures each place from home: city-wide moments stay,
the rest only within 6 km. The giver's own words get one Responses API (low) question per board, and the weather one
more. Places also finds coffee nearby; Images a photo for each card near the top of the board; Flights the cheapest
flight on the next two weekends. Sunrise and sunset are worked out locally.
The city list is kept for the city's day (packs/_city/ here, Vercel Blob when hosted); the giver's answer for a day and
Places lookups for a month (research_cache.json). The board's blocks only choose what it shows."""
import concurrent.futures as cf, datetime as dt, hashlib, json, math, pathlib, re
from zoneinfo import ZoneInfo
from . import parallel_api as P
from .fetch import download, host_of

SECTIONS = ["coffee", "new_restaurants", "music", "comedy", "whats_on", "local_news"]  # the board's blocks; "custom" is the giver's own words
NEAR_KM = 6  # a city list item tied to one place shows only within this far of home (city-wide moments always show)
ASK_KM = 4  # their own words: a walk time within this far
WALK_KM = 2.4  # a half-hour walk: farther than this, cards say how many km away instead
LOCATE_KM = 40  # Places looks this far for a named place, so a far one is found (and dropped) rather than missed
PHOTOS = 18  # the top of the ranked board gets photos (three pages)
FRESH = {"answer": dt.timedelta(hours=24), "places": dt.timedelta(days=30)}
QUESTIONS = "q4"  # bump when the giver's question or its schema changes: saved answers from other versions are dropped
CITY_V = "c1"  # bump when the city brief or its schema changes
CITY_EFFORT = "medium"  # Responses API effort for the city list: "high" researches deeper, for 5x the price and about 3x the time
COUNTRY = {"US": "USA", "GB": "UK", "IN": "India", "AU": "Australia", "KR": "South Korea", "JP": "Japan", "FR": "France", "DE": "Germany", "CA": "Canada", "SG": "Singapore"}
WIDE = {"city wide", "citywide", "whole city"}
VIA = "the Parallel Responses API"  # named on each card
WHAT = [("ice cream", "Ice cream"), ("coffee", "Coffee"), ("espresso", "Coffee"), ("café", "Café"), ("cafe", "Café"), ("bakery", "Bakery"), ("tea", "Tea")]
ROOT = pathlib.Path(__file__).resolve().parents[1]

S = lambda d: {"type": "string", "description": d}
obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
listof = lambda item: obj({"items": {"type": "array", "items": item}})
CITY_ITEM = obj({
    "kind": {"type": "string", "enum": ["event", "opening", "news", "seasonal", "place"], "description": "event: a show, game, market, festival or exhibition on a date. opening: a place that opened recently. "
                                                                                                        "news: a reported story. seasonal: a moment of the season (lights, a holiday, the first snow). place: a place that isn't new, only when it answers their ask"},
    "title": S("Name of the event, place or story, in English with Latin letters"),
    "flap": S("Title for an airport-style board: max 19 characters, Latin letters, words separated by spaces, e.g. 'XMAS MARKET'"),
    "status": S("Short status for the board, max 12 characters, e.g. 'SAT 8PM', 'OPENED NOV', 'FREE', 'TIL DEC 24'"),
    "why": S("Why someone who lives there would care, one plain sentence under 25 words"),
    "date": S("YYYY-MM-DD. An event or seasonal moment: the day it starts. An opening: the day it opened (YYYY-MM if the day isn't reported). News: the day it was published. Empty if none"),
    "until": S("Last day as YYYY-MM-DD for something that runs over several days, else empty"),
    "time": S("Start time like '7:00 PM', or empty"),
    "place": S("Name and street address of the venue or place, or empty if it isn't at one place"),
    "price": S("'Free' or a price like '$45', or empty"),
    "for": {"type": "string", "enum": ["music", "comedy", "food", "news", "ask", "other"], "description": "Which of the things they especially like this serves (food = new places to eat), 'ask' if it answers what they asked for, else 'other'"},
    "urgent": {"type": "boolean", "description": "True only for severe weather nearby now or in the next few days"},
    "outlet": S("Publication or site that reported or listed it"),
    "source_url": S("URL of that page"),
    "area": S("The neighborhood it's in, or 'city-wide' for something the whole city shares, like a festival, a holiday moment or a transit shutdown"),
})
CITY_BOARD = obj({"items": {"type": "array", "items": CITY_ITEM, "description": "Most worth knowing first"}})
PICK = obj({"title": S("Name of the place, event or thing, in Latin letters"), "flap": S("Name for an airport-style board: max 19 characters, Latin letters, words separated by spaces"),
            "status": S("Short status for the board, max 12 characters, e.g. 'OPEN TIL 9PM', 'SAT 2PM', 'FREE', 'WON 112-98'"),
            "detail": S("What it is and why it fits the ask, one plain sentence under 25 words"),
            "place": S("Name and street address if it's a place or happens at one; empty if not"),
            "date": S("Date as YYYY-MM-DD if it's dated (an event, a game); empty if not"), "outlet": S("Site it came from"), "source_url": S("URL")})
WEATHER = obj({"temp": {"type": "number", "description": "Current temperature"}, "unit": S("'F' in the US, 'C' elsewhere"),
               "sky": S("Current sky in 1 to 3 words, e.g. 'Clear', 'Partly cloudy', 'Light rain', 'Snow', 'Fog', 'Haze'"),
               "wind": S("Current wind like 'N 9 mph' or 'NE 15 km/h'"), "tomorrow": S("Tomorrow's forecast in under 20 words")})


LIKES = {"music": "live music", "comedy": "comedy", "new_restaurants": "new places to eat", "local_news": "local news"}  # ticks the city's research leans toward
TASTE = {"find": ["on", "new", "news"], "likes": list(LIKES.values()), "less": []}  # every tick, nothing added: the list shared by the city


def words(xs, n=6):
    """Their own 'more of' or 'less of' words, tidied: a few short phrases, no repeats."""
    out = []
    for x in xs or []:
        x = re.sub(r"\s+", " ", re.sub(r"[^\w\s'&+.-]", "", str(x))).strip()[:40]
        if x and x.lower() not in {o.lower() for o in out}:
            out.append(x)
    return out[:n]


def taste(ticked, more=(), less=()):
    """What a board's research looks for, leans toward and leaves out: its ticks plus the 'more of' and 'less of' set on
    the display. None when that's the city's default, so the board shares the city's list."""
    find = [k for k, on in (("on", any(b in ticked for b in ("music", "comedy", "whats_on"))), ("new", "new_restaurants" in ticked), ("news", "local_news" in ticked)) if on]
    t = {"find": find or TASTE["find"], "likes": [v for k, v in LIKES.items() if k in ticked] + words(more), "less": words(less)}
    return None if t == TASTE else t


def _and(xs, oxford=False):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + ("," if oxford and len(xs) > 2 else "") + " and " + xs[-1]


def city_brief(city, region, today, t=None):
    """The city's one research question. Naming what to leave out kept the list on brief better than asking for "what a
    friend would mention". `t` (from taste()) changes what it looks for, leans toward and leaves out; without it, it's
    the city's shared list."""
    t = t or TASTE
    end, since = today + dt.timedelta(days=6), today - dt.timedelta(days=60)
    find = {"on": f"what's on from today through {end:%A %B %d} (shows, games, markets, festivals, exhibitions, seasonal moments)",
            "new": f"places that opened in the last 60 days (since {since:%B %d})",
            "news": f"the stories people across {city} have been talking about in the last 14 days, "
                    "the kind a friend would mention on a call: a loved place opening or closing, a festival or a big match, a cultural moment, a local win, or a controversy everyone knows"}
    return (f"Today is {today:%A %B %d, %Y}. Someone who lives in {city} ({region}) is sending a small window into their city to family far away. "
            f"Find what's most worth knowing about {city} right now, the way a well-informed local friend would tell it: "
            f"{_and([find[k] for k in t['find']], oxford=True)}. "
            + (f"They especially like {_and(t['likes'])}: lean toward those, but include anything better. " if t["likes"] else "") +
            "Cover the whole city: the big moments everyone there shares, and the best things in its different neighborhoods, so someone living in any part of it "
            "would find something near them. Say which neighborhood each one is in, or city-wide. "
            "List everything that clears that bar, most worth knowing first. Each must be specific and confirmed by a source. "
            "No two from the same venue or series, no chain or franchise openings, no ads, no national news. "
            "Leave out transit and road works, closures and diversions, council, planning and zoning matters, neighborhood infrastructure, and open mics or house and student showcases. "
            + (f"They asked for less of {_and(t['less'])}: leave those out too. " if t["less"] else "") +
            "No crime, accidents or deaths. Mark urgent only for severe weather in the next few days: a storm, heavy snow, a heatwave, dense fog or flooding. "
            "Write names in English with Latin letters. Leave something out rather than guess.")


def ask_question(where, today, ask):
    """The giver's own words: one small question per board."""
    return (f"Today is {today:%A %B %d, %Y}. What they asked for, in their own words: \"{ask}\". The person lives in {where}. If it's about places or things to do, keep to within 4 km of there; "
            "if it's about something else (a team, a topic, a hobby), answer that. Dated things from today on, or the latest results. Up to 5. Write names in English with Latin letters. "
            "Leave the list empty rather than guess.")


class FileStore:
    """Where city lists are kept between boards: a folder here; hosting.py passes one backed by Vercel Blob."""
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)

    def get(self, key):
        p = self.folder / f"{key}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def put(self, key, value):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{key}.json").write_text(json.dumps(value, indent=1, ensure_ascii=False))


def city_list(city, region, today, store=None, force=False, t=None):
    """What's most worth knowing in the city today, ranked: one Responses API call per city per day, shared by every
    board there. A board whose display asked for more or less of something (`t`, from taste()) gets its own run,
    shared with any board that asked for the same."""
    store = store or FileStore(ROOT / "packs" / "_city")
    key = slug(f"{city} {region}") + ("-" + hashlib.sha1(json.dumps(t, sort_keys=True).encode()).hexdigest()[:8] if t else "")
    got = None if force else store.get(key)
    if got and got.get("date") == today.isoformat() and got.get("v") == CITY_V:
        return got
    out, secs = P.responses(city_brief(city, region, today, t), CITY_BOARD, CITY_EFFORT, "city", timeout=600)
    got = {"city": city, "date": today.isoformat(), "v": CITY_V, "seconds": round(secs), "taste": t, "items": out["items"]}
    store.put(key, got)
    return got


def weather(where):
    """The weather right now and tomorrow's forecast: one Responses API call, low effort."""
    return P.responses(f"Current weather right now in {where}: temperature, sky and wind, and tomorrow's forecast.", WEATHER, "low", "weather")[0]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def same(n):
    return re.sub(r"[^a-z0-9]", "", n.lower())[:10]


def name_match(query, name):
    import difflib
    q = [w for w in re.findall(r"[a-z0-9']+", query.lower()) if w not in {"the", "cafe", "co", "inc"}]
    n = re.findall(r"[a-z0-9']+", name.lower())
    overlap = sum(1 for w in q if w in n) / max(1, len(q))
    return overlap + 0.2 * difflib.SequenceMatcher(None, " ".join(q), " ".join(n)).ratio()


def km_between(lat1, lon1, lat2, lon2):
    """Straight-line distance in km."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(12742 * math.asin(math.sqrt(a)), 2)


def walk(km):
    return max(1, round((km or 0) * 1000 / 80))


def clean_name(n, places=()):
    """A listing's name without its branch or city: 'Downtown - Blue Door Coffee' and 'Blue Door Coffee | Downtown' -> 'Blue Door Coffee'."""
    parts = [x.strip() for x in re.split(r"\s+[·|–-]\s+", n) if x.strip()]
    n = next((x for x in parts if x.lower() not in places), parts[0] if parts else n)
    return re.sub(r",?\s+(Co\.?,?\s*)?(Inc\.?|LLC)$", "", n).strip()


def what_from(p, fallback="Café"):
    name, desc = p.get("name", "").lower(), (p.get("description") or "").lower()
    for text in (name, desc):  # the name is the strongest signal; whole words only
        for k, v in WHAT:
            if re.search(rf"\b{re.escape(k)}\b", text):
                return v
    return fallback


def day(s, fmt="%b %-d"):
    """'2026-10-13' -> 'Oct 13'; '2026-10' -> 'October'; anything else unchanged."""
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?$", (s or "").strip())
    if not m:
        return s or ""
    return dt.date(int(m[1]), int(m[2]), int(m[3])).strftime(fmt) if m[3] else dt.date(int(m[1]), int(m[2]), 1).strftime("%B")


def within(s, start, end):
    """Is a YYYY-MM-DD (or YYYY-MM) date between start and end? Answers outside a section's window are dropped."""
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?$", (s or "").strip())
    if not m:
        return False
    d = dt.date(int(m[1]), int(m[2]), int(m[3] or 1))
    return (start.replace(day=1) if not m[3] else start) <= d <= end


def sun_times(lat, lon, date, tz):
    """NOAA sunrise/sunset approximation. Returns local minutes after midnight."""
    n = date.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(math.radians(lat)) * math.cos(decl)) - math.tan(math.radians(lat)) * math.tan(decl)))
    off = dt.datetime(date.year, date.month, date.day, 12, tzinfo=ZoneInfo(tz)).utcoffset().total_seconds() / 60
    return round(720 - 4 * (lon + ha) - eqt + off), round(720 - 4 * (lon - ha) - eqt + off)


def fmt_min(m):
    h, mm = divmod(int(m) % 1440, 60)
    return f"{h % 12 or 12}:{mm:02d} {'AM' if h < 12 else 'PM'}"


def photo_for(d, key, objective, query, min_w=400):
    (d / "photos").mkdir(exist_ok=True)
    out = d / "photos" / f"{key}.jpg"
    if out.exists():
        return {"file": f"photos/{key}.jpg", "credit": json.loads((d / "photos" / f"{key}.json").read_text()).get("credit", "")}
    try:
        res = P.images(objective, [query], n=6)
    except Exception as e:  # noqa: BLE001
        print("images failed", key, e); return None
    for x in res:
        if x.get("image_url") and download(x["image_url"], out, min_w=min_w):
            credit = host_of(x.get("source_page_url"))
            (d / "photos" / f"{key}.json").write_text(json.dumps({"credit": credit, "source": x.get("source_page_url")}))
            return {"file": f"photos/{key}.jpg", "credit": credit}
    return None


def parse_day(s):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", (s or "").strip())
    return dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None


def run(cfg, d, force=False, force_research=False, city_store=None):
    p = d / "data.json"
    if p.exists() and not force:
        return json.loads(p.read_text())
    stamp = dt.datetime.now(dt.timezone.utc)
    rc = d / "research_cache.json"  # their answer (a day) and Places lookups (a month)
    cache = {k: v for k, v in (json.loads(rc.read_text()) if rc.exists() and not force_research else {}).items()
             if stamp - dt.datetime.fromisoformat(v["at"]) < FRESH["places" if k.startswith("places:") else "answer"]
             and (k.startswith("places:") or v.get("v") == QUESTIONS)}
    home, city, country = cfg["home"]["query"], cfg["city"], cfg.get("country")
    if not country:
        raise SystemExit(f"{cfg['slug']}: the config needs a \"country\", its ISO 3166 two-letter code (citypack.setup writes it)")
    region = COUNTRY.get(country, country)
    whole = {city.lower(), cfg["home"]["label"].lower()}  # the city and neighborhood: not a listing's name, and no walk time
    board = cfg.get("board") or {}
    custom = board.get("custom")
    ticked = list(board.get("blocks") or SECTIONS)
    more, less = words(board.get("more")), words(board.get("less"))  # set on the display (hosting.py reads them from prefs.json)
    t = taste(ticked, more, less)

    def places(query, km=8.0, n=5):  # a Places search near home, kept for a month
        key = f"places:{query}|{km}"
        if key not in cache:
            cache[key] = {"at": stamp.isoformat(), "result": P.places(query, home, country, km, n)}
        return cache[key]["result"]

    def places_at(query, where, km, n=5):  # a Places search around somewhere else in the city, kept for a month
        key = f"places:{query}|{km}|@{where}"
        if key not in cache:
            cache[key] = {"at": stamp.isoformat(), "result": P.places(query, where, country, km, n)}
        return cache[key]["result"]

    def locate(it, near_home=False):
        """The Places result that is this item's place, searched around its own neighborhood (a search around home finds
        nearby namesakes), with the distance from home worked out from its coordinates. None if Places can't find it."""
        name, area = it["place"].split(",")[0], (it.get("area") or "").strip()
        anchor = home if near_home or not area or area.lower() in whole else f"{area}, {city}"
        best = max(places_at(it["place"], anchor, LOCATE_KM), key=lambda r: name_match(name, r["name"]), default=None)
        if not best or name_match(name, best["name"]) < 0.5 or best.get("latitude") is None: return None
        return {**best, "distance_km": km_between(lat, lon, best["latitude"], best["longitude"])}

    def area_km(area):  # roughly how far a neighborhood is: the first thing Places finds there
        r = places_at(f"{area}, {city}", f"{area}, {city}", 3, 1)
        return km_between(lat, lon, r[0]["latitude"], r[0]["longitude"]) if r and r[0].get("latitude") is not None else None

    g = places(home, 3, 1)[0]
    lat, lon, tz = g["latitude"], g["longitude"], g.get("timezone") or "UTC"
    now = dt.datetime.now(ZoneInfo(tz))
    today = now.date()
    v = cfg.get("visit")
    dates = []
    if v:  # the next two weekends, Friday and Saturday
        dd = today + dt.timedelta(days=1)
        while len(dates) < 4:
            if dd.weekday() in (4, 5): dates.append(dd)
            dd += dt.timedelta(days=1)
    with cf.ThreadPoolExecutor(8) as ex:
        f_city = ex.submit(city_list, city, region, today, city_store, force_research, t)
        f_ask = ex.submit(P.responses, ask_question(home, today, custom["ask"]), listof(PICK), "low", "custom") if custom and "custom" not in cache else None
        f_coffee = ex.submit(places, "coffee", 1.0, 8) if "coffee" in ticked else None
        f_wx = ex.submit(weather, home)
        f_fares = [(dd, ex.submit(P.flights, v["from"], v["to"], dd.isoformat())) for dd in dates]
        listed = f_city.result()
        if f_ask:
            try: cache["custom"] = {"at": stamp.isoformat(), "v": QUESTIONS, "result": f_ask.result()[0]}
            except Exception as e: print("their question failed", e)  # noqa: BLE001,E701
        asked = ((cache.get("custom") or {}).get("result") or {}).get("items", []) if custom else []
        items = listed["items"]
        wide = lambda it: (it.get("area") or "").lower().replace("-", " ").strip() in WIDE or (it["kind"] == "seasonal" and not it["place"].strip())

        # Places for every place the list and their answer name: how far from home, so far ones drop off
        named = lambda it: it["place"].strip() and it["place"].split(",")[0].strip().lower() not in whole
        jobs = [it for it in items if named(it) and not wide(it)] + [c for c in asked if named(c)]
        found = {id(it): x for it, x in zip(jobs, ex.map(lambda it: locate(it, near_home="area" not in it), jobs))}
        # a place Places can't find is measured by its neighborhood instead, so a far one still drops off
        areas = sorted({it["area"].strip() for it in items if id(it) in found and not found[id(it)] and (it.get("area") or "").strip() and it["area"].strip().lower() not in whole})
        by_area = dict(zip(areas, ex.map(area_km, areas)))
        km = lambda it: (found.get(id(it)) or {}).get("distance_km")
        rough = lambda it: km(it) if km(it) is not None else by_area.get((it.get("area") or "").strip())
        walk_in = lambda it, lim: walk(km(it)) if km(it) is not None and km(it) <= min(lim, WALK_KM) else None
        far = lambda it: round(km(it), 1) if km(it) is not None and WALK_KM < km(it) <= NEAR_KM else None  # past a half-hour walk, the card says how far

        def near(it):
            if wide(it): return True
            if it["kind"] == "opening": return km(it) is not None and km(it) <= NEAR_KM  # an opening Places can't find nearby isn't on the board
            return rough(it) is None or rough(it) <= NEAR_KM

        fares = []
        for dd, f in f_fares:
            try: rs = f.result()
            except Exception as e: print("flights failed", dd, e); rs = None  # noqa: BLE001,E701  (one date failing doesn't stop the board)
            if rs:
                x = min(rs, key=lambda q: q.get("price", 1e9)); o = x["outbound"]
                fares.append({"d": dd.isoformat(), "p": int(x["price"]), "from": o["departure_airport"], "num": o["segments"][0]["flight_number"], "dep": o["departure_time"], "stops": o.get("stops", 0)})
        try:
            wx = f_wx.result()
        except Exception as e:  # noqa: BLE001
            print("weather failed", e); wx = {"temp": 0, "unit": "F", "sky": "Clear", "wind": "", "tomorrow": ""}

        spots, seen = [], set()
        for x in (f_coffee.result() if f_coffee else []):
            n = clean_name(x["name"], whole)
            if same(n) in seen or not x.get("opening_hours"): continue
            seen.add(same(n))
            spots.append({"key": "p-" + slug(n), "name": n, "what": what_from(x), "walk": walk(x.get("distance_km")), "hours": x["opening_hours"], "block": "coffee"})

        # the city's ranked list, as the board's cards: openings, events and news, each keeping its rank
        evs, nws, via = [], [], VIA
        for rank, it in enumerate(items):
            k, n = it["kind"], clean_name(it["title"], whole)
            if not near(it) or same(n) in seen: continue
            start, last = parse_day(it["date"]), parse_day(it["until"]) or parse_day(it["date"])
            if k == "opening":
                if not within(it["date"], today - dt.timedelta(days=60), today): continue
                x = found.get(id(it)) or {}
                spots.append({"key": "p-" + slug(n), "name": n, "what": "", "blurb": it["why"], "walk": walk_in(it, NEAR_KM), "hours": x.get("opening_hours") or {},
                              "km": far(it), "new": f"Opened {day(it['date'])}", "source": f"{it['outlet']}, found with {via}", "block": "new_restaurants", "rank": rank})
            elif k in ("event", "seasonal"):
                if (k == "event" and not start) or (start and start > today + dt.timedelta(days=6)) or (last and last < today): continue
                evs.append({"key": "e-" + slug(it["title"]), "title": it["title"], "short": (it["flap"] or it["title"])[:20], "venue": it["place"].split(",")[0], "walk": walk_in(it, NEAR_KM), "km": far(it),
                            "date": it["date"], "until": it["until"], "block": it["for"] if it["for"] in ("music", "comedy") else "whats_on", "tonight": start == today,
                            "ongoing": bool(start and start < today), "time": it["time"] or (start.strftime("%a") if start else ""), "price": it["price"] or "",
                            "status": it["status"][:12].upper(), "blurb": it["why"], "source": it["outlet"], "via": via, "rank": rank})
            elif k == "news":
                if not within(it["date"], today - dt.timedelta(days=15), today): continue
                nws.append({"key": "n-" + slug(it["flap"] or it["title"]), "flap": (it["flap"] or it["title"])[:19].upper(), "status": it["status"][:10].upper(), "h": it["title"], "sum": it["why"],
                            "outlet": it["outlet"], "date": day(it["date"]), "place": it["place"].split(",")[0], "walk": walk_in(it, NEAR_KM), "km": far(it), "urgent": bool(it["urgent"]),
                            "block": "local_news", "via": via, "rank": rank})
            else:
                continue
            seen.add(same(n))
        cust = [{"key": "c-" + slug(c["title"]), "title": c["title"], "flap": c["flap"][:19].upper(), "status": c["status"][:12].upper(), "detail": c["detail"],
                 "where": c["place"].split(",")[0], "walk": walk_in(c, ASK_KM), "when": day(c["date"], "%a %b %-d"), "source": c["outlet"], "block": "custom"} for c in asked]

        # a photo for each card near the top of the board
        top = sorted([x for x in spots if "rank" in x] + evs + nws, key=lambda x: x["rank"])[:PHOTOS]
        jobs = []
        for x in top:
            if x["key"].startswith("p-"): jobs.append((x["key"], f"Photo of {x['name']} in {city}", f"{x['name']} {city}"))
            elif x["key"].startswith("e-"): jobs.append((x["key"], f"Photo of {x['venue'] or x['title']} or of {x['title']} in {city}", f"{x['title']} {x['venue']}"))
            else: jobs.append((x["key"], f"Photo illustrating this {city} news story: {x['h']}", f"{x['h']} {city}"))
        jobs += [(c["key"], f"Photo of {c['title']} in {city}", f"{c['title']} {city}") for c in cust[:4]]
        photos = {k: v for k, v in zip([j[0] for j in jobs], ex.map(lambda j: photo_for(d, *j), jobs)) if v}
    rc.write_text(json.dumps(cache, indent=1, ensure_ascii=False))
    for coll in (spots, evs, nws, cust):
        for x in coll:
            if x["key"] in photos: x["photo"] = x["key"]

    rise, sset = sun_times(lat, lon, today, tz)
    giver_tz = cfg.get("giver", {}).get("tz")
    here = now.astimezone(ZoneInfo(giver_tz)) if giver_tz else None
    data = {
        "slug": cfg["slug"], "city": city, "label": cfg["home"]["label"], "tz": tz, "lat": lat, "lon": lon, "captured": now.isoformat(),
        "now": {"day": now.strftime("%A").lower(), "min": now.hour * 60 + now.minute, "there": now.strftime("%-I:%M %p"), "thereDay": now.strftime("%A"),
                "here": here.strftime("%-I:%M %p") if here else "", "hereDay": here.strftime("%A") if here else "", "hereCity": cfg.get("giver", {}).get("city", ""),
                "offsetH": round((here.utcoffset() - now.utcoffset()).total_seconds() / 3600) if here else 0},
        "weather": {"temp": round(wx["temp"]), "unit": wx["unit"], "sky": wx["sky"], "wind": wx["wind"], "tomorrow": wx["tomorrow"],
                    "sunrise": fmt_min(rise), "sunset": fmt_min(sset), "riseMin": rise, "setMin": sset},
        "giverTz": giver_tz, "fromName": cfg.get("from_name") or "", "toName": cfg.get("to_name") or "", "places": spots, "events": evs, "news": nws, "custom": cust, "fares": fares, "photos": photos,
        "board": {"blocks": [b for b in ticked if b in SECTIONS], "custom": {"label": custom.get("label", "YOUR PICKS"), "ask": custom["ask"]} if custom else None,
                  "more": more, "less": less, "prefs_at": board.get("prefs_at")},
        "visit": {"to": (v or {}).get("to", []), "fromLabel": (v or {}).get("label_from", "")},
    }
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    return data
