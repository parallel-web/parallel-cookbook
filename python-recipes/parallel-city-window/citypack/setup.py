"""Set up a city the pipeline hasn't drawn yet: python3 -m citypack.setup "<neighborhood>" "<city>" [--out configs/<slug>.json]

One Task run works out what the art step needs from just a neighborhood and a city: the skyline view people there
know, image searches for it, whether there's water in front, the train and bus that serve the neighborhood, and the
airports visitors fly into. It writes configs/<slug>.json, which you can read and edit before the (paid) art runs.
run.py calls this on its own when a gift names a city with no config yet."""
import argparse, json, pathlib, re

from . import parallel_api as P

ROOT = pathlib.Path(__file__).resolve().parents[1]
S = lambda d: {"type": "string", "description": d}
VEHICLE = lambda kind, eg: {
    "type": "object",
    "properties": {
        "name": S(f"What locals call it, short, e.g. {eg}"),
        "line": S("Operator and mode, e.g. 'MBTA subway', 'Muni bus', 'TfL bus'"),
        "photo_query": S("An image search that finds a clear side view of this vehicle, e.g. 'MBTA Red Line train car side view'"),
        "describe": S("Its look in one phrase for an illustrator: body colour, stripes, front, e.g. 'silver body, red stripe and red front'"),
        "text": S("Two plain sentences for a card: what it looks like and where it stops near the neighborhood"),
    },
    "required": ["name", "line", "photo_query", "describe", "text"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "country": S("ISO 3166 two-letter country code, e.g. 'US', 'GB', 'AU'"),
        "skyline_view": S("The one view of the city's skyline that someone living in the neighborhood would know best, phrased like "
                          "'the Boston skyline seen across the Charles River from Cambridge'. It must be a real, often-photographed view."),
        "skyline_queries": {"type": "array", "items": S("An image search for photos of exactly that view"), "description": "Three image searches"},
        "water": {"type": "boolean", "description": "True if a river, bay, harbour or lake sits in front of the skyline in that view"},
        "train": VEHICLE("train", "'Red Line', 'N Judah', 'Northern line'. The rail, subway, tram or streetcar line that serves the neighborhood"),
        "bus": VEHICLE("bus", "'City bus', 'Muni bus'. The city's ordinary bus"),
        "airports": {"type": "array", "items": S("IATA code"), "description": "The one to three airports visitors fly into for this city, main one first"},
    },
    "required": ["country", "skyline_view", "skyline_queries", "water", "train", "bus", "airports"],
    "additionalProperties": False,
}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def city_config(hood, city, out=None, processor="core"):
    res = P.task(f"Neighborhood: {hood}. City: {city}. Work out the details below for a picture of this city as seen by someone who lives in this neighborhood.",
                 SCHEMA, processor=processor)
    tr, bus = res["train"], res["bus"]
    cfg = {
        "slug": slug(city), "city": city, "country": res["country"],
        "home": {"query": f"{hood}, {city}", "label": hood},
        "spots": [],
        "skyline": {"view": res["skyline_view"], "queries": res["skyline_queries"][:3], "pick": None},
        "water": bool(res["water"]),
        "transit": [{"kind": "train", **tr}, {"kind": "bus", **bus}],
        "visit": {"to": res["airports"][:3]},
        "processor": "core",
        "made_by": "citypack.setup (one Task run); check before running the art step",
    }
    out = pathlib.Path(out) if out else ROOT / "configs" / f"{cfg['slug']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    print(f"city config: {out}")
    return cfg


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("hood"); ap.add_argument("city"); ap.add_argument("--out")
    a = ap.parse_args()
    print(json.dumps(city_config(a.hood, a.city, a.out), indent=2, ensure_ascii=False))
