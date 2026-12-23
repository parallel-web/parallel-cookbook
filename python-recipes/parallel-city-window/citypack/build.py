"""Pack step: put one city's art, landmarks and data into pack.json, with the images inlined."""
import base64, io, json
from PIL import Image
from .fetch import host_of


def enc(path, w=None, fmt="JPEG", q=80, lossless=False):
    im = Image.open(path)
    im = im.convert("RGBA" if fmt == "WEBP" else "RGB")
    if w and im.size[0] > w:
        im = im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, fmt, quality=q, **({"method": 6, "lossless": lossless} if fmt == "WEBP" else {"optimize": True}))
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(b.getvalue()).decode()


def make_pack(cfg, d, art, lms, data, art_dir=None):
    ad = art_dir or d  # art and buildings may live in the city's folder, shared by every gift there
    photos = {k: {"src": enc(d / v["file"], w=560), "credit": v.get("credit", "")} for k, v in data["photos"].items()}
    ref = art.get("reference", {})
    out_art = {"city": enc(ad / "city.png", fmt="WEBP", q=100, lossless=True), "cityMeta": art["city"], "water": bool(cfg.get("water")),
               "credit": f"Drawn once from a photo found with Parallel Images ({host_of(ref.get('source'))}), with Gemini 2.5 Flash Image"}
    transit = {}
    for k, t in art.get("transit", {}).items():
        out_art[k] = enc(ad / t["sprite"], fmt="WEBP", q=100, lossless=True)
        photos[f"{k}_photo"] = {"src": enc(ad / t["photo"]["file"], w=560), "credit": host_of(t["photo"].get("source"))}
        transit[k] = {"name": t["name"], "line": t["line"], "text": t.get("text") or f"This is what the {t['name']} looks like in {cfg['city']}.", "photo": f"{k}_photo", "aspect": t["size"][0] / t["size"][1]}
    landmarks = []
    for lm in lms:
        if lm.get("photo"):
            photos[lm["key"]] = {"src": enc(ad / lm["photo"]["file"], w=560), "credit": host_of(lm["photo"].get("source"))}
        landmarks.append({k: lm.get(k) for k in ("key", "name", "box", "height_ft", "year", "fact", "look", "more")} | ({"photo": lm["key"]} if lm.get("photo") else {}))
    pack = {**data, "photos": photos, "art": out_art, "transit": transit, "landmarks": landmarks}
    (d / "pack.json").write_text(json.dumps(pack))
    return pack
