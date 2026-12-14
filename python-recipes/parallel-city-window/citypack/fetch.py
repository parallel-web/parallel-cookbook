"""Fetching images found with Parallel Images. Shared by the art, landmark and data steps, and light enough for the
hosted refresh job (no numpy, no Gemini)."""
import io
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import urllib3
from PIL import Image

STOCK = ("gettyimages", "shutterstock", "alamy", "istockphoto", "dreamstime", "123rf", "depositphotos", "stock.adobe", "agefotostock", "bigstockphoto")
MAX_BYTES = 12 * 1024 * 1024


def _image_bytes(url):
    """Search results and redirects are untrusted. Connect to the checked public IP, keeping TLS tied to the host."""
    for _ in range(4):
        u = urllib3.util.parse_url(url)
        if u.scheme != "https" or not u.host or u.auth or u.port not in (None, 443):
            raise ValueError("Expected a public HTTPS image")
        host = u.host.strip("[]")
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ip = ipaddress.ip_address(addresses[0][4][0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError("Non-public image address")
        with urllib3.HTTPSConnectionPool(str(ip), server_hostname=host, assert_hostname=host, timeout=15) as pool:
            with pool.urlopen("GET", u.request_uri, headers={"Host": u.host, "User-Agent": "Mozilla/5.0"},
                              redirect=False, retries=False, preload_content=False, decode_content=False) as r:
                redirect = r.get_redirect_location()
                if redirect:
                    url = urljoin(url, redirect)
                    continue
                if r.status != 200:
                    raise ValueError(f"Image request returned {r.status}")
                body = r.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise ValueError("Image is too large")
                return body
    raise ValueError("Too many image redirects")


def download(url, out, min_w=600):
    """Fetch an image found with Parallel Images and save it as a JPEG. Skips watermarked stock-photo hosts."""
    if not url or any(s in url.lower() for s in STOCK):
        return None
    try:
        with Image.open(io.BytesIO(_image_bytes(url))) as src:
            if src.width < min_w or src.width * src.height > 24_000_000:
                return None
            im = src.convert("RGB")
    except (OSError, ValueError, urllib3.exceptions.HTTPError, Image.DecompressionBombError):
        return None
    im.thumbnail((1600, 1600), Image.LANCZOS)
    im.save(out, quality=88)
    return im.size


def host_of(url):
    h = urlparse(url or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h
