"""Small Parallel API client for the city-pack pipeline: Task, Responses, Places, Images and Flights over plain HTTP.
Reads PARALLEL_API_KEY from the environment or from .env.local in this folder. Get a key at https://platform.parallel.ai"""
import json, os, threading, time
import requests

BASE = "https://api.parallel.ai"


def _key():
    """Read when a call is made, so steps that make no calls (building a bundle from a pack) need no key."""
    if os.environ.get("PARALLEL_API_KEY"):  # citypack/__init__.py has read .env.local into the environment
        return os.environ["PARALLEL_API_KEY"]
    raise SystemExit("Set PARALLEL_API_KEY in the environment or in .env.local (get a key at https://platform.parallel.ai).")


def _headers():
    return {"x-api-key": _key(), "Content-Type": "application/json"}


def post(path, body, timeout=120):
    for attempt in range(3):
        r = requests.post(BASE + path, headers=_headers(), json=body, timeout=timeout)
        if r.status_code in (429, 500, 502, 503) and attempt < 2:
            time.sleep(3 * (attempt + 1)); continue
        r.raise_for_status()
        return r.json()


def places(query, near, country, max_km=1.0, n=8):
    """Places near somewhere: `near` is a neighborhood, address or landmark, `country` its ISO 3166 two-letter code."""
    return post("/v1/places/search", {"query": query, "location": {"country_code": country, "near": near},
                                      "max_distance_km": max_km, "advanced_settings": {"max_results": n}}).get("results", [])


def images(objective, queries, n=8):
    return post("/v1/images/search", {"objective": objective, "search_queries": queries, "advanced_settings": {"max_results": n}}).get("results", [])


def flights(origins, destinations, date, n=3):
    """One-way flights on a date, cheapest first. Prices are in US dollars, which is what the screen shows."""
    return post("/v1/flights/search", {"origins": origins, "destinations": destinations, "departure_date": date, "sort": "price",
                                       "currency": "USD", "advanced_settings": {"max_results": n}}).get("results", [])


_RESPONSES_SLOTS = threading.BoundedSemaphore(4)


def responses(input_text, schema, effort="medium", name="answer", timeout=180):
    """Responses API (OpenAI-compatible): one question answered with live web research, as JSON matching `schema`.
    Returns (answer, seconds)."""
    body = {"model": "parallel", "reasoning": {"effort": effort}, "input": input_text,
            "text": {"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}}}
    with _RESPONSES_SLOTS:
        t0 = time.time()
        for attempt in range(2):
            r = requests.post(BASE + "/v1/responses", headers={"Authorization": f"Bearer {_key()}", "Content-Type": "application/json"},
                              json=body, timeout=timeout)
            if r.status_code == 429 and attempt == 0:
                time.sleep(15); continue
            r.raise_for_status(); break
    res = r.json()
    if res.get("status") not in (None, "completed"):
        raise RuntimeError(f"responses {res.get('id')} {res.get('status')}: {res.get('error') or res.get('incomplete_details')}")
    text = "".join(c.get("text", "") for o in res.get("output", []) if o.get("type") == "message" for c in o.get("content", []))
    return json.loads(text), time.time() - t0


def task(input_text, schema, processor="core", poll=4, max_wait=900):
    """Run a Task with a JSON output schema and return the parsed content."""
    run = post("/v1/tasks/runs", {"input": input_text, "processor": processor,
                                  "task_spec": {"output_schema": {"type": "json", "json_schema": schema}}})
    rid = run["run_id"]
    t0 = time.time()
    while time.time() - t0 < max_wait:
        r = requests.get(f"{BASE}/v1/tasks/runs/{rid}", headers=_headers(), timeout=60)
        r.raise_for_status()
        st = r.json().get("status")
        if st == "completed":
            res = requests.get(f"{BASE}/v1/tasks/runs/{rid}/result", headers=_headers(), timeout=120)
            res.raise_for_status()
            out = res.json()["output"]
            content = out.get("content")
            return json.loads(content) if isinstance(content, str) else content
        if st in ("failed", "cancelled"):
            raise RuntimeError(f"task {rid} {st}: {r.json()}")
        time.sleep(poll)
    raise TimeoutError(f"task {rid} still running after {max_wait}s")
