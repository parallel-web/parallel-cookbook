"""Make a pack: python3 -m citypack.run configs/<city>.json   (a city)
               python3 -m citypack.run gifts/<code>.json      (a gift: one person's board in a city that's already drawn)
Options: [--steps art,landmarks,data,pack] [--force art,landmarks,data,research]

Art and buildings are made once per city and cached in packs/<city>/. A gift names its city with "art_from"
and only gets its own board data (packs/<gift>/), not art.
A gift for a city with no config yet sets the city up first (citypack.setup, one Task run), then makes the city,
then the gift. Each step caches its output, so re-running is free unless you --force a step."""
import argparse, json, pathlib, time
from . import art, landmarks, data, build, setup

ROOT = pathlib.Path(__file__).resolve().parents[1]
PERSONAL = {"spots", "board", "giver", "home", "from_name", "to_name", "frame", "visit"}  # a gift's own, never borrowed from its city's config


def load(path):
    """A gift only says what's personal; fill in the city's art settings from configs/<city>.json."""
    cfg = json.loads(pathlib.Path(path).read_text())
    if "art_from" in cfg:
        base = ROOT / "configs" / f"{cfg['art_from']}.json"
        if not base.exists():  # a city we haven't drawn: work out its skyline, transit and airports, using this gift as its example
            city = setup.city_config(cfg["home"]["label"], cfg["city"], out=base)
            city.update({"slug": cfg["art_from"], "board": cfg.get("board", {}), "giver": cfg.get("frame", {}),
                         "visit": {**city["visit"], **{k: v for k, v in cfg.get("visit", {}).items() if k != "to"}}})
            base.write_text(json.dumps(city, indent=2, ensure_ascii=False))
        city = json.loads(base.read_text())
        cfg = {**{k: v for k, v in city.items() if k not in PERSONAL}, "spots": [], **cfg}
        cfg["visit"] = {"to": city.get("visit", {}).get("to", []), **{k: v for k, v in cfg.get("visit", {}).items() if k != "to"}}
    if "frame" in cfg:  # where the frame sits: its clock and the airports for "come visit"
        cfg["giver"] = cfg["frame"]
    return cfg


def seed_research(cfg, d, ad):
    """A gift in the city's own neighborhood can reuse the city's researched blocks (data.py drops any older than a day)."""
    src, dst = ad / "research_cache.json", d / "research_cache.json"
    city_p = ROOT / "configs" / f"{cfg.get('art_from')}.json"
    if dst.exists() or not src.exists() or not city_p.exists() or d == ad:
        return
    city = json.loads(city_p.read_text())
    if city.get("home", {}).get("query") != cfg["home"]["query"]:
        return
    cache = json.loads(src.read_text())
    if (city.get("board") or {}).get("custom") != (cfg.get("board") or {}).get("custom"):
        cache.pop("custom", None)
    dst.write_text(json.dumps(cache))
    print(f"reusing {len(cache)} researched blocks from {ad.name}")


def build_one(cfg, steps, force):
    d = ROOT / "packs" / cfg["slug"]
    ad = ROOT / "packs" / cfg.get("art_from", cfg["slug"])  # where this city's art lives
    d.mkdir(parents=True, exist_ok=True); ad.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    A = L = D = None
    if "art" in steps or "pack" in steps:
        A = art.run(cfg, ad, force="art" in force); print(f"art ok ({time.time() - t0:.0f}s)", A["city"])
    if A is None and (ad / "art.json").exists():
        A = json.loads((ad / "art.json").read_text())
    if "landmarks" in steps or "pack" in steps:
        L = landmarks.run(cfg, ad, A, processor=cfg.get("processor", "core"), force="landmarks" in force); print(f"landmarks ok ({time.time() - t0:.0f}s)", [x["name"] for x in L])
    if "data" in steps or "pack" in steps:
        seed_research(cfg, d, ad)
        D = data.run(cfg, d, force="data" in force, force_research="research" in force)
        print(f"data ok ({time.time() - t0:.0f}s): {len(D['places'])} places, {len(D['events'])} events, {len(D['news'])} news, {len(D['fares'])} fares, weather {D['weather']['sky']}")
    if "pack" in steps:
        build.make_pack(cfg, d, A, L, D, art_dir=ad); print(f"pack ok: packs/{cfg['slug']}/pack.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--steps", default="art,landmarks,data,pack")
    ap.add_argument("--force", default="")
    a = ap.parse_args()
    cfg = load(a.config)
    steps, force = a.steps.split(","), set(filter(None, a.force.split(",")))
    city = cfg.get("art_from")
    if city and city != cfg["slug"] and not (ROOT / "packs" / city / "pack.json").exists():
        print(f"{cfg['city']} has no pack yet, so making the city first")
        build_one(load(ROOT / "configs" / f"{city}.json"), ["art", "landmarks", "data", "pack"], force)
    build_one(cfg, steps, force)


if __name__ == "__main__":
    main()
