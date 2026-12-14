"""Art step: one drawing per city, made once.

1. Parallel Images finds freely licensed photos of the skyline view; the best one is the reference.
2. Gemini redraws it in the house style (base.png, also the style reference for everything else).
3. Gemini redraws that with a flat green sky and a flat magenta ground, so code can cut out just the city.
4. Each transit vehicle: Parallel Images finds a real photo, Gemini draws a side-view sprite in the house style.
Time of day, weather, the street and water are all code in the screen (screen/city-window.js), the same for every city."""
import io, json, pathlib
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from . import parallel_api as P
from .fetch import download, host_of  # noqa: F401 (landmarks.py imports download from here)

VISION_MODEL = "gemini-3.5-flash"  # text+vision model for judging photos and finding buildings
STYLE = ("a bold, minimal mid-century travel poster: big flat shapes in about six solid colours, hard crisp edges, "
         "each building simplified to its silhouette with at most a few clean rows of windows, no texture, no grain, no halftone, "
         "no gradients, no fine detail, nothing blurry. Low detail, high clarity, like a cut-paper print. "
         "No text, no lettering, no logos, no signs with words, no people, no boats, no frame or border.")
FREE = {"pexels.com": 3, "unsplash.com": 3, "pixabay.com": 3, "commons.wikimedia.org": 2, "upload.wikimedia.org": 2, "wikipedia.org": 2, "flickr.com": 1, "staticflickr.com": 1}


_CLIENT = None


def _creds():
    """Application-default credentials, or the gcloud CLI's own login when those need a fresh sign-in."""
    import subprocess
    import google.auth, google.auth.transport.requests
    from google.oauth2.credentials import Credentials
    try:
        c, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        c.refresh(google.auth.transport.requests.Request())
        return c
    except Exception:  # noqa: BLE001
        return Credentials(token=subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip())


def _gemini():
    """One shared client: a client that gets garbage-collected closes its connection mid-request. GEMINI_API_KEY uses the
    Gemini API; GOOGLE_CLOUD_PROJECT uses Vertex AI with your Google Cloud login."""
    global _CLIENT
    if _CLIENT is None:
        import os
        key, project = os.environ.get("GEMINI_API_KEY"), os.environ.get("GOOGLE_CLOUD_PROJECT")
        if not key and not project:
            raise SystemExit("The art and landmark steps draw with Gemini: set GEMINI_API_KEY, or GOOGLE_CLOUD_PROJECT for Vertex AI.")
        from google import genai
        if key:
            _CLIENT = genai.Client(api_key=key)
        else:
            _CLIENT = genai.Client(vertexai=True, project=project, location="global", credentials=_creds())
    return _CLIENT


def _part(path):
    from google.genai import types
    p = pathlib.Path(path)
    return types.Part.from_bytes(data=p.read_bytes(), mime_type="image/png" if p.suffix == ".png" else "image/jpeg")


def gen_image(parts, out, aspect="21:9"):
    from google.genai import types
    r = _gemini().models.generate_content(model="gemini-2.5-flash-image", contents=parts, config=types.GenerateContentConfig(
        response_modalities=["IMAGE"], image_config=types.ImageConfig(aspect_ratio=aspect)))
    for p in r.candidates[0].content.parts:
        if p.inline_data and p.inline_data.data:
            Image.open(io.BytesIO(p.inline_data.data)).save(out)
            return out
    raise RuntimeError(f"no image returned for {out}")


def skyline_reference(cfg, d):
    sk = cfg["skyline"]
    cache = d / "skyline_candidates.json"
    if cache.exists():
        cands = json.loads(cache.read_text())
    else:
        res = P.images(f"Wide, freely licensed photo (Pexels, Unsplash, Pixabay or Wikimedia Commons) of {sk['view']}, the most recognizable view of the city's skyline",
                       sk.get("queries") or [sk["view"]], n=12)
        cands = []
        for i, x in enumerate(res):
            src = x.get("source_page_url") or ""
            score = max([v for k, v in FREE.items() if k in host_of(src) or k in host_of(x.get("image_url"))] or [0])
            out = d / f"cand_{i:02d}.jpg"
            size = download(x.get("image_url"), out, min_w=1000) if x.get("image_url") else None
            if not size:
                continue
            aspect = size[0] / size[1]
            sat = np.asarray(Image.open(out).convert("HSV"))[:, :, 1].mean() / 255
            score += (1 if size[0] >= 1400 else 0) + (1 if 1.45 <= aspect <= 3.2 else 0) - (3 if sat < 0.12 else 0)  # skip black-and-white shots
            cands.append({"file": out.name, "score": score, "source": src, "title": x.get("title"), "size": size})
        cands.sort(key=lambda c: -c["score"])
        cache.write_text(json.dumps(cands, indent=1))
        # contact sheet so a person can override the pick in the config
        sheet = Image.new("RGB", (4 * 320, ((len(cands) + 3) // 4) * 210), "white"); dr = ImageDraw.Draw(sheet)
        for i, c in enumerate(cands):
            im = Image.open(d / c["file"]); im.thumbnail((316, 180))
            sheet.paste(im, ((i % 4) * 320, (i // 4) * 210)); dr.text(((i % 4) * 320 + 4, (i // 4) * 210 + 184), f"{i}: score {c['score']} {host_of(c['source'])}", fill="black")
        sheet.save(d / "skyline_candidates.jpg", quality=80)
    if not cands:
        raise SystemExit("No usable skyline photos found. Add better skyline.queries to the config.")
    pick = sk.get("pick")
    if pick is None:
        pick = judge(cfg, d, cands)
    return cands[pick]


def judge(cfg, d, cands):
    """Gemini looks at the freely licensed candidates and picks the most recognizable view of the city."""
    from google.genai import types
    free = [i for i, c in enumerate(cands) if c["score"] >= 2] or list(range(len(cands)))
    free = free[:8]
    parts = []
    for n, i in enumerate(free):
        im = Image.open(d / cands[i]["file"]); im.thumbnail((640, 640)); b = io.BytesIO(); im.save(b, "JPEG", quality=80)
        parts += [f"Photo {n}:", types.Part.from_bytes(data=b.getvalue(), mime_type="image/jpeg")]
    parts.append(f"Which photo is the most recognizable, iconic view of {cfg['skyline']['view']}? Prefer a wide view where the city's famous towers and landmarks are clear, "
                 "in colour, without people, text or watermarks in front. Reply as JSON: {\"best\": <photo number>, \"why\": <short reason>}.")
    r = _gemini().models.generate_content(model=VISION_MODEL, contents=parts, config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    try:
        best = int(json.loads(r.text)["best"])
        print("skyline pick:", json.loads(r.text))
        return free[best] if 0 <= best < len(free) else free[0]
    except Exception:
        return free[0]


def unframe(path):
    """Crop a flat border the model sometimes paints round the picture (black or white), in place. True if it did."""
    im = Image.open(path).convert("RGB"); a = np.asarray(im).astype(np.int32); h, w, _ = a.shape; c = a[2, 2]
    def band(lines):  # how many outer lines are all the corner colour
        n = 0
        for line in lines:
            if (np.abs(line - c).sum(axis=-1) < 60).mean() < 0.97: break
            n += 1
        return n
    t, b = band(a[i] for i in range(h // 5)), band(a[h - 1 - i] for i in range(h // 5))
    l, r = band(a[:, j] for j in range(w // 5)), band(a[:, w - 1 - j] for j in range(w // 5))
    if min(t, b, l, r) < 4:  # a frame goes all the way round; a sky alone touches only the top
        return False
    im.crop((l + 2, t + 2, w - r - 2, h - b - 2)).save(path)
    return True


def key_city(raw_path, out_path):
    """Cut out the city: sky = top colour followed down each column; ground = flat magenta band below.
    Sky showing through gaps (under a bridge's arch, between towers) is cut out too, by its colour."""
    unframe(raw_path)
    im = Image.open(raw_path).convert("RGB")
    a = np.asarray(im).astype(np.int32)
    h, w, _ = a.shape
    top = np.zeros(w, dtype=np.int32)
    for x in range(w):
        col = a[:, x, :]; ref = col[:12].mean(axis=0); run = 0; y0 = h - 1
        for y in range(12, h):
            if np.sqrt(((col[y] - ref) ** 2).sum()) > 46:
                run += 1
                if run >= 3: y0 = y - 2; break
            else:
                run = 0; ref = ref * 0.85 + col[y] * 0.15
        top[x] = y0
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    magenta = (r - g > 70) & (b - g > 40) & (r > 120)
    bottom = np.full(w, h, dtype=np.int32)
    for x in range(w):
        ys = np.where(magenta[:, x])[0]
        ys = ys[ys > top[x]]
        if len(ys) > 8: bottom[x] = int(ys.min())
    ground = int(np.median(bottom))
    alpha = np.zeros((h, w), dtype=np.uint8)
    for x in range(w):
        alpha[top[x]:min(bottom[x], ground + 2), x] = 255
    alpha[magenta] = 0
    sky = np.median(a[:6].reshape(-1, 3), axis=0)
    alpha[np.abs(a - sky).sum(axis=-1) < 60] = 0  # sky seen through gaps in the skyline
    al = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(0.8))
    px = np.asarray(im).copy()
    spill = (px[:, :, 1].astype(int) > px[:, :, 0].astype(int) + 25) & (px[:, :, 1].astype(int) > px[:, :, 2].astype(int) + 25) & (np.asarray(al) < 255)
    px[spill, 1] = ((px[spill, 0].astype(int) + px[spill, 2].astype(int)) // 2).astype(np.uint8)
    rgba = Image.fromarray(px).convert("RGBA"); rgba.putalpha(al)
    rgba.save(out_path, optimize=True)  # full resolution; layout works in 1024-wide units
    W = 1024; s = W / w
    sky_top = int(top.min() * s)
    peak_cols = np.where(top <= top.min() + 6)[0]
    meta = {"w": W, "h": round(h * s), "px": [w, h], "skyTop": sky_top, "ground": int(min(ground, h) * s), "peakX": int(np.median(peak_cols) * s)}
    return meta


def key_sprite(raw_path, out_path, max_w=720):
    """Cut a vehicle out of its background. The model sometimes paints a frame round the picture (uneven, in another
    colour) or uses another background colour than the one asked for, so read each side from the edge inward: the
    innermost flat line is the background and flat lines outside it in another colour are frame, cropped side by side.
    Then clear the background that connects to the edge (and, for a vivid key colour, wherever it shows), so a white
    bus on white keeps its white parts."""
    im = Image.open(raw_path).convert("RGB"); a = np.asarray(im).astype(np.int32); h, w, _ = a.shape
    sides = []  # per side (top, bottom, left, right): the colours of the flat lines from the edge inward
    for k in range(4):
        cols = []
        for i in range((h if k < 2 else w) // 3):
            line = a[i] if k == 0 else a[h - 1 - i] if k == 1 else a[:, i] if k == 2 else a[:, w - 1 - i]
            c = np.median(line, axis=0)
            if (np.abs(line - c).sum(axis=-1) < 60).mean() < 0.9:
                break
            cols.append(c)
        sides.append(cols)
    inner = [cols[-1] for cols in sides if cols] or [np.median(a[:8, :8].reshape(-1, 3), axis=0)]
    bg = min(inner, key=lambda c: sum(np.abs(c - o).sum() for o in inner))  # the colour most sides agree on
    t, b, l, r = (next((i for i, c in enumerate(cols) if np.abs(c - bg).sum() < 90), 0) for cols in sides)
    if t or b or l or r:  # a frame: crop each side by its own width
        im = im.crop((l, t, w - r, h - b)); a = np.asarray(im).astype(np.int32); h, w, _ = a.shape
    close = Image.fromarray(np.where(np.abs(a - bg).sum(axis=-1) < 90, 255, 0).astype(np.uint8)).copy()  # copy: writable
    for x, y in [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)] + [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]:
        if close.getpixel((x, y)) == 255:
            ImageDraw.floodfill(close, (x, y), 128)
    m = np.asarray(close)
    alpha = np.where(m == 128, 0, 255).astype(np.uint8)
    if bg.max() - bg.min() > 150:
        alpha[m == 255] = 0
    al = Image.fromarray(alpha).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.6))
    rgba = im.copy(); rgba.putalpha(al)
    rgba = rgba.crop(Image.fromarray(alpha).getbbox()); rgba.thumbnail((max_w, 220), Image.LANCZOS)
    rgba.save(out_path, optimize=True)
    return rgba.size


def _greenish(text, photo):
    """Is this vehicle green (said so, or mostly green in its photo)?"""
    if "green" in text.lower():
        return True
    a = np.asarray(Image.open(photo).convert("RGB").resize((96, 64))).astype(int)
    return ((a[:, :, 1] > a[:, :, 0] + 25) & (a[:, :, 1] > a[:, :, 2] + 25)).mean() > 0.15


def run(cfg, d, force=False):
    d.mkdir(parents=True, exist_ok=True)
    meta_p = d / "art.json"
    meta = json.loads(meta_p.read_text()) if meta_p.exists() and not force else {}
    old = meta.get("reference")
    # the photo is picked once per city; later runs (and every gift in the city) reuse it
    ref = old if old and (d / old["file"]).exists() and not force and not cfg["skyline"].get("pick") else skyline_reference(cfg, d)
    meta["reference"] = ref
    if force or not (d / "base.png").exists():
        gen_image([_part(d / ref["file"]), f"Redraw this exact view of {cfg['skyline']['view']} as {STYLE} Keep every building in the same place with the same height and silhouette so the skyline stays recognizable. Wide panoramic composition. Golden hour light."], d / "base.png")
    unframe(d / "base.png")
    if force or not (d / "cutout_raw.png").exists():
        gen_image([_part(d / "base.png"), "Make this same illustration again in exactly the same bold, flat, low-detail poster style (same solid colours, same simplified shapes, hard crisp edges, no texture), with the identical buildings and trees. It must look like a print, not a photo. Keep the buildings' own colours from this image (brick reds, sandstone, cream, slate and glass blues) but light them with even daylight, without the orange sunset glow. "
                   "Keep the skyline in the lower half of the picture. Replace the entire sky with a perfectly flat, pure bright green (#00FF00) that fills all of the sky down to the rooftops and between the buildings. "
                   "Replace everything below the bottom of the buildings and trees (river, water, roads, foreground) with a perfectly flat, pure magenta (#FF00FF) band. No text."], d / "cutout_raw.png")
    if force or "city" not in meta:
        meta["city"] = key_city(d / "cutout_raw.png", d / "city.png")
    meta.setdefault("transit", {})
    for t in cfg.get("transit", []):
        k = t["kind"]
        if not force and k in meta["transit"] and (d / f"{k}.png").exists():
            continue
        photo = None  # the setup's search first, then plainer ones, so a vehicle isn't skipped for one narrow query
        for q, min_w in ((t["photo_query"], 600), (f"{t['name']} {cfg['city']}", 450), (f"{t['line']} {cfg['city']}", 450)):
            for x in P.images(f"Clear photo of {t['name']} ({t['line']}) in {cfg['city']}, the whole vehicle visible from the side", [q], n=8):
                if x.get("image_url") and download(x["image_url"], d / f"{k}_photo.jpg", min_w=min_w):
                    photo = {"file": f"{k}_photo.jpg", "source": x.get("source_page_url"), "title": x.get("title")}; break
            if photo:
                break
        if not photo:
            print("no transit photo for", k); continue
        bg = "pure magenta (#FF00FF)" if _greenish(t.get("describe", ""), d / photo["file"]) else "pure bright green (#00FF00)"  # never key a green vehicle on green
        gen_image([_part(d / photo["file"]), _part(d / "base.png"),
                   f"Draw {t.get('describe', 'the vehicle in the photo')} as a flat side view, facing right, the whole vehicle visible, in exactly the same illustration style as the second image: {STYLE} "
                   f"Place it alone on a perfectly flat, {bg} background with no ground, no shadow and nothing else."], d / f"{k}_raw.png")
        size = key_sprite(d / f"{k}_raw.png", d / f"{k}.png")
        meta["transit"][k] = {**t, "photo": photo, "sprite": f"{k}.png", "size": size}
    meta_p.write_text(json.dumps(meta, indent=1))
    return meta
