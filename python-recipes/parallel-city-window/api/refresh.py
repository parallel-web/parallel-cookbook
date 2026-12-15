"""Vercel cron (vercel.json): every hour, refresh every hosted gift's board. The work is in citypack/hosting.py."""
import json, os, pathlib, sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        secret = os.environ.get("CRON_SECRET")
        if not secret or self.headers.get("authorization") != f"Bearer {secret}":  # only Vercel's cron may run it
            self.send_response(401); self.end_headers(); return
        missing = [k for k in ("PARALLEL_API_KEY", "BLOB_READ_WRITE_TOKEN") if not os.environ.get(k)]
        if missing:
            self.send_response(503); self.end_headers(); self.wfile.write(f"not ready: set {', '.join(missing)}".encode()); return
        from citypack import hosting
        out = hosting.refresh_all(budget=float(os.environ.get("REFRESH_BUDGET_S", "180")))
        print(json.dumps(out, ensure_ascii=False))
        body = json.dumps({"gifts": out}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(body)
