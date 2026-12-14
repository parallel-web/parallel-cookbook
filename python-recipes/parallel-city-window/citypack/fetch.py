"""Fetching images found with Parallel Images. Shared by the art, landmark and data steps, and light enough for the
hosted refresh job (no numpy, no Gemini)."""
import io
from urllib.parse import urlparse
import requests
from PIL import Image

STOCK = ("gettyimages", "shutterstock", "alamy", "istockphoto", "dreamstime", "123rf", "depositphotos", "stock.adobe", "agefotostock", "bigstockphoto")


def download(url, out, min_w=600):
    """Fetch an image found with Parallel Images and save it as a JPEG. Skips watermarked stock-photo hosts."""
    if not url or any(s in url.lower() for s in STOCK):
        return None
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        return None
    if im.size[0] < min_w:
        return None
    if im.size[0] > 1600:
        im = im.resize((1600, round(im.size[1] * 1600 / im.size[0])), Image.LANCZOS)
    im.save(out, quality=88)
    return im.size


def host_of(url):
    h = urlparse(url or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h
