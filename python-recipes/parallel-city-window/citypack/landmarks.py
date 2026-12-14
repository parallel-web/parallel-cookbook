"""Tappable buildings: Parallel Task names the recognizable towers in the view and their facts,
Gemini marks where each one sits in the drawing, Parallel Images finds a real photo of each."""
import json, re
from . import parallel_api as P
from .art import download

SCHEMA = {
    "type": "object",
    "properties": {"buildings": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string", "description": "Common name of the building, e.g. 'Prudential Tower'"},
        "height_ft": {"type": "string", "description": "Roof height in feet, digits only, e.g. '749'. Empty if unknown."},
        "year": {"type": "string", "description": "Year completed, e.g. '1964'. Empty if unknown."},
        "fact": {"type": "string", "description": "One plain, specific sentence a visitor would find interesting. Under 25 words. No superlatives you can't source."},
        "look": {"type": "string", "description": "How to spot it in the skyline, under 12 words, e.g. 'tallest, with a radio antenna on top'"}},
        "required": ["name", "height_ft", "year", "fact", "look"], "additionalProperties": False}}},
    "required": ["buildings"], "additionalProperties": False,
}


S = lambda d: {"type": "string", "description": d}
DETAIL = {
    "type": "object",
    "properties": {
        "also_known_as": S("Other names people use for it, comma separated, or empty"),
        "floors": S("Number of floors above ground, digits only, or empty"),
        "architect": S("Lead architect or firm, or empty"),
        "style": S("Architectural style in 1 to 4 words, e.g. 'Modernist glass curtain wall'"),
        "use": S("What's inside today in under 12 words, e.g. 'Offices, shops and an observation deck'"),
        "story": S("Two or three plain sentences on how it came to be and why people know it. No superlatives you can't source."),
        "facts": {"type": "array", "items": S("One specific, checkable fact under 22 words"), "description": "Three short facts a visitor would enjoy"},
        "visit": S("Can the public go in or up? Name the deck or space, and opening hours or price if known, in under 30 words. Say 'Not open to the public' if not."),
        "nickname_or_quirk": S("A nickname, local joke or quirk about the building in under 20 words, or empty"),
    },
    "required": ["also_known_as", "floors", "architect", "style", "use", "story", "facts", "visit", "nickname_or_quirk"],
    "additionalProperties": False,
}


def detail(cfg, name, processor):
    return P.task(f"The building or structure '{name}' in the {cfg['city']} skyline ({cfg['skyline']['view']}). Research it and fill in the fields from reliable sources.", DETAIL, processor=processor)


def boxes(art_png, names, looks=None):
    """Ask Gemini to find each named building in the drawing. Returns {name: [x0, y0, x1, y1] in 0..1}."""
    from google.genai import types
    from .art import _gemini, VISION_MODEL
    listing = "\n".join(f"{i}: {n}" + (f" (look for: {looks[i]})" if looks and looks[i] else "") for i, n in enumerate(names))
    prompt = ("This is an illustration of a city skyline. For each numbered building or structure below that is clearly visible, return its bounding box around the whole of it. "
              "Reply as a JSON list of {\"i\": <number from the list>, \"box_2d\": [ymin, xmin, ymax, xmax]} with coordinates 0-1000. Skip buildings you cannot find.\n" + listing)
    r = _gemini().models.generate_content(model=VISION_MODEL, contents=[types.Part.from_bytes(data=open(art_png, "rb").read(), mime_type="image/png"), prompt],
                                          config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    items = json.loads(r.text)
    if isinstance(items, dict):
        items = next((v for v in items.values() if isinstance(v, list)), [])
    out = {}
    for item in items:
        try:
            y0, x0, y1, x1 = item["box_2d"]
            lab = str(item.get("label") or item.get("name") or "")  # it sometimes answers with a label: "1: Jal Mahal" or just the name
            num = re.match(r"\s*(\d+)", lab)
            i = int(item["i"]) if "i" in item else int(num[1]) if num else next(k for k, n in enumerate(names) if n.lower() in lab.lower())
        except (TypeError, ValueError, KeyError, StopIteration):
            continue
        if 0 <= i < len(names):
            out[names[i]] = [x0 / 1000, y0 / 1000, x1 / 1000, y1 / 1000]
    print("found in drawing:", list(out))
    return out


def run(cfg, d, art_meta, processor="core", force=False):
    p = d / "landmarks.json"
    if p.exists() and not force:
        return json.loads(p.read_text())
    tp = d / "landmarks_task.json"
    res = json.loads(tp.read_text()) if tp.exists() and not force else None
    if res is None:
      res = P.task(f"List the 3 to 6 most recognizable buildings or structures (towers, bridges, palaces, forts, opera houses and the like) visible in {cfg['skyline']['view']}, ordered left to right as seen from that viewpoint. "
                 "Only include ones a person would actually see from there, the best known first if there are more than 6.", SCHEMA, processor=cfg.get("landmark_processor", "base"))
      tp.write_text(json.dumps(res, indent=1))
    found = res.get("buildings", []) if isinstance(res, dict) else []
    names = [b["name"] for b in found]
    looks = [b.get("look", "") for b in found]
    bx = {}
    # vision is a little flaky on flat art: ask about the drawing a few times (and the base drawing, same layout) and keep
    # the first box found for each landmark, so every one that's there becomes tappable
    for img in ([d / "cutout_raw.png"] * 3 + [d / "base.png"]) if names else []:
        for n, box in boxes(img, names, looks).items():
            bx.setdefault(n, box)
        if len(bx) == len(names): break
    meta = art_meta["city"]
    # richer facts for each building we could place, one Task per building, in parallel and cached
    dp = d / "landmarks_detail.json"
    details = json.loads(dp.read_text()) if dp.exists() and not force else {}
    todo = [b["name"] for b in found if b["name"] in bx and b["name"] not in details]
    if todo:
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(len(todo)) as ex:
            for n, res in zip(todo, ex.map(lambda n: detail(cfg, n, cfg.get("landmark_detail_processor", "core")), todo)):
                details[n] = res
        dp.write_text(json.dumps(details, indent=1))
    out = []
    for i, b in enumerate(found):
        if b["name"] not in bx:
            continue
        x0, y0, x1, y1 = bx[b["name"]]
        # boxes are on the raw drawing; the cut-out keeps the same frame, so scale to the cut-out size
        box = [round(x0 * meta["w"]), round(y0 * meta["h"]), round(x1 * meta["w"]), round(y1 * meta["h"])]
        photo = None
        for x in P.images(f"Clear photo of {b['name']} in {cfg['city']} skyline", [b["name"]], n=6):
            if x.get("image_url") and download(x["image_url"], d / f"landmark_{i}.jpg", min_w=500):
                photo = {"file": f"landmark_{i}.jpg", "source": x.get("source_page_url")}; break
        out.append({"key": f"lm{i}", **b, "box": box, "photo": photo, "more": details.get(b["name"])})
    p.write_text(json.dumps(out, indent=1))
    return out
