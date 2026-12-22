"""One substantiation as a stream of events. Shared by the local server and any hosted function.

Events (one JSON object per line):
  {"stage":"pulling", "t"}                       claims pull started
  {"stage":"claims", "claims":[…], "tool_calls":[…], "ledger_title", "t"}
  {"stage":"verifying", "n", "t"}                 verification started for all claims (in parallel)
  {"stage":"claim_started", "claim_id", "t"}
  {"stage":"claim_result", "claim_id", "verification", "verdict", "tool_calls", "sources", …, "t"}
  {"stage":"claim_error", "claim_id", "error", "t"}
  {"stage":"done", "stats", "t"}
  {"stage":"error", "error"}
"""
import collections
import json
import os
import queue
import sys
import threading
import time
import traceback

import substantiate

MAX_CLAIMS = 8
PROCESSORS = {"pro", "core", "ultra"}

# PUBLIC_MODE=1 (the public deployment): at most PUBLIC_MAX_CLAIMS claims per run, pro only,
# and per-IP plus per-instance daily limits. In-memory per server instance: a backstop, not
# an exact quota. Each run costs about $0.03 + $0.10 per claim at list price.
PUBLIC_MODE = os.environ.get("PUBLIC_MODE", "").strip() in ("1", "true", "yes")
PUBLIC_MAX_CLAIMS = int(os.environ.get("PUBLIC_MAX_CLAIMS", "4"))
RUN_LIMIT, RUN_WINDOW_S = int(os.environ.get("RUN_LIMIT", "4")), int(os.environ.get("RUN_WINDOW_SECONDS", "600"))
DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT", "150"))  # runs per instance per UTC day


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits = collections.defaultdict(collections.deque)
        self._day, self._day_count = None, 0

    def check(self, key, limit, window_s, daily=True):
        """Record a hit; return an error message when a limit is exceeded."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return f"Too many runs from this address. Try again in a few minutes (limit {limit} per {window_s // 60} minutes)."
            q.append(now)
            if daily:
                today = time.strftime("%Y-%m-%d", time.gmtime())
                if self._day != today:
                    self._day, self._day_count = today, 0
                if self._day_count >= DAILY_LIMIT:
                    return "This demo has reached its daily limit. Try again tomorrow."
                self._day_count += 1
        return None


LIMITER = RateLimiter()


def client_ip(headers):
    forwarded = headers.get("x-forwarded-for") or headers.get("x-real-ip") or ""
    return forwarded.split(",")[0].strip() or "unknown"


def public_config():
    return {"public_mode": PUBLIC_MODE, "max_claims": PUBLIC_MAX_CLAIMS if PUBLIC_MODE else MAX_CLAIMS,
            "processors": ["pro"] if PUBLIC_MODE else sorted(PROCESSORS)}
# List price per Task run, USD (docs.parallel.ai/getting-started/pricing, Dec 2026).
LIST_PRICE = {"lite": 0.005, "base": 0.01, "core": 0.025, "pro": 0.10, "ultra": 0.30}
PULL_PROCESSOR = "core"


def parse_request(raw: bytes):
    try:
        body = json.loads(raw)
        product = str(body.get("product", "")).strip()
        page = str(body.get("page", "")).strip()
        limit = int(body.get("limit", 4))
        processor = str(body.get("processor", "pro")).strip()
    except Exception:
        raise ValueError("Send JSON with product, page and limit.")
    if product not in substantiate.PRODUCTS:
        raise ValueError("Unknown product.")
    if page not in substantiate.PRODUCTS[product]["pages"]:
        raise ValueError("Unknown page for that product.")
    max_claims = PUBLIC_MAX_CLAIMS if PUBLIC_MODE else MAX_CLAIMS
    if not 1 <= limit <= max_claims:
        raise ValueError(f"Choose 1 to {max_claims} claims.")
    if processor not in PROCESSORS or (PUBLIC_MODE and processor != "pro"):
        raise ValueError("Unknown processor.")
    return product, page, limit, processor


def events(product: str, page: str, limit: int, processor: str):
    started = time.perf_counter()
    t = lambda: round(time.perf_counter() - started, 2)
    yield {"stage": "pulling", "t": t(), "connector": substantiate.connector()[0]}
    try:
        pulled = substantiate.pull_claims(product, page, limit)
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        yield {"stage": "error", "error": "Could not pull the claim ledger from the library. Run it again.", "t": t()}
        return
    claims = pulled["claims"]
    pulled_seconds = t()
    yield {"stage": "claims", "seconds": pulled_seconds, "cost_usd": LIST_PRICE[PULL_PROCESSOR], "processor": PULL_PROCESSOR, "claims": claims, "tool_calls": pulled["tool_calls"],
           "ledger_title": pulled["ledger_title"], "run_id": pulled["run_id"], "t": t()}
    if not claims:
        yield {"stage": "done", "stats": {"claims": 0}, "t": t()}
        return
    yield {"stage": "verifying", "n": len(claims), "processor": processor, "t": t()}
    q = queue.Queue()

    def work(claim):
        t_start = t()
        q.put({"stage": "claim_started", "claim_id": claim["claim_id"], "t": t_start})
        try:
            result = substantiate.verify_claim(claim, processor)
            result.update({"stage": "claim_result", "t": t(), "seconds": round(t() - t_start, 2),
                           "cost_usd": LIST_PRICE[processor]})
            q.put(result)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            msg = str(exc)
            if "MNPI" in msg:
                short, error = "blocked", "Parallel declined this run: the org's MNPI (material non-public information) screening blocked the request. Nothing was researched."
            elif "HTTP 4" in msg:
                short, error = "rejected", "Parallel rejected this run (" + msg.split("HTTP ", 1)[1][:3] + "). Nothing was researched."
            else:
                short, error = "failed", "This verification failed. Run it again."
            q.put({"stage": "claim_error", "claim_id": claim["claim_id"], "error": error, "short": short, "t": t()})

    threads = [threading.Thread(target=work, args=(c,), daemon=True) for c in claims]
    for th in threads:
        th.start()
    finished, stats = 0, {"claims": len(claims), "verified": 0, "qualified": 0, "not_verified": 0, "needs_review": 0,
                          "library_queries": 0, "web_sources": 0, "library_hits": 0, "errors": 0,
                          "pull_seconds": pulled_seconds, "claim_seconds": [], "cost_usd": LIST_PRICE[PULL_PROCESSOR]}
    while finished < len(claims):
        ev = q.get()
        if ev["stage"] == "claim_result":
            finished += 1
            stats[ev["verdict"]["status"]] += 1
            stats["library_queries"] += ev["library_queries"]
            stats["web_sources"] += ev["web_sources"]
            if ev["verification"]["evidence_origin"] in ("private_library", "both"):
                stats["library_hits"] += 1
            stats["claim_seconds"].append(ev["seconds"])
            stats["cost_usd"] = round(stats["cost_usd"] + ev["cost_usd"], 4)
        elif ev["stage"] == "claim_error":
            finished += 1
            stats["errors"] += 1
        yield ev
    stats["library_queries"] += sum(1 for c in pulled["tool_calls"] if c["server_name"] == substantiate.CONNECTOR_NAME)
    cs = stats["claim_seconds"]
    stats["avg_claim_seconds"] = round(sum(cs) / len(cs), 1) if cs else None
    stats["fastest_claim_seconds"] = round(min(cs), 1) if cs else None
    yield {"stage": "done", "stats": stats, "t": t()}
