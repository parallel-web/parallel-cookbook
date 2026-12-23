"""Local server for the demo.

GET  /                   the page (public/)
GET  /examples.json      products and pages
GET  /api/config         public mode, claim cap, processors
POST /api/substantiate   {"product","page","limit","processor"} -> NDJSON events

Run: python3 server.py [port]   (needs PARALLEL_API_KEY; LIBRARY_MCP_URL for the dev stand-in)
"""
import json
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import runs

PUBLIC = pathlib.Path(__file__).parent / "public"
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/parallel-lockup.svg": ("parallel-lockup.svg", "image/svg+xml"),
         "/fonts.css": ("fonts.css", "text/css"),
         "/examples.json": ("examples.json", "application/json")}
CONFIG_PATH = "/api/config"


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == CONFIG_PATH:
            return self.send(200, json.dumps(runs.public_config()).encode(), "application/json")
        if path not in FILES:
            return self.send(404, b"not found", "text/plain")
        name, content_type = FILES[path]
        self.send(200, (PUBLIC / name).read_bytes(), content_type)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/api/substantiate":
            return self.send(404, b"not found", "text/plain")
        try:
            product, page, limit, processor = runs.parse_request(raw)
        except ValueError as exc:
            return self.send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
        headers = {k.lower(): v for k, v in self.headers.items()}
        if limited := runs.LIMITER.check("run:" + runs.client_ip(headers), runs.RUN_LIMIT, runs.RUN_WINDOW_S):
            return self.send(429, json.dumps({"error": limited}).encode(), "application/json")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        for event in runs.events(product, page, limit, processor):
            try:
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8870
    print(f"http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
