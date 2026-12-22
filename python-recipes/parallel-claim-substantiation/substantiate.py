"""The integration, with no web server: pull a product's claim ledger from the private
evidence library (Turbopuffer, attached to a Parallel Task run as a data connector), then
verify each claim with a Task run that searches the library first and the open web second.

    python3 substantiate.py nurtec --page acute-efficacy --limit 4

Env: PARALLEL_API_KEY. LIBRARY_MCP_URL overrides the connector URL (dev stand-in).
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

API = "https://api.parallel.ai"
FIELD_BASIS_BETA = "field-basis-2025-11-25"
CONNECTOR_NAME = "turbopuffer"
CONNECTOR_URL = "https://search-mcp-preview.turbopuffer.com/mcp"
ROOT = os.path.dirname(os.path.abspath(__file__))

PRODUCTS = {
    "nurtec": {"brand": "Nurtec ODT", "generic": "rimegepant", "display": "Nurtec ODT (rimegepant)",
               "condition": "acute and preventive treatment of migraine",
               "pages": {"acute-efficacy": "https://nurtec.pfizerpro.com/acute-efficacy",
                         "preventive-efficacy": "https://nurtec.pfizerpro.com/preventive-efficacy",
                         "safety": "https://nurtec.pfizerpro.com/safety"}},
    "velsipity": {"brand": "Velsipity", "generic": "etrasimod", "display": "Velsipity (etrasimod)",
                  "condition": "moderately to severely active ulcerative colitis",
                  "pages": {"efficacy-data": "https://velsipity.pfizerpro.com/efficacy/efficacy-data",
                            "safety": "https://velsipity.pfizerpro.com/safety",
                            "home": "https://velsipity.pfizerpro.com/"}},
}


def connector():
    return [{"type": "url", "name": CONNECTOR_NAME, "url": os.environ.get("LIBRARY_MCP_URL") or CONNECTOR_URL}]


def _request(method, path, body=None, timeout=300):
    key = os.environ.get("PARALLEL_API_KEY")
    if not key:
        raise RuntimeError("PARALLEL_API_KEY is not set")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "x-api-key": key, "Content-Type": "application/json", "parallel-beta": FIELD_BASIS_BETA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read().decode(errors='replace')[:400]}")


def run_task(input_text, schema, processor, timeout_s=900):
    run_id = _request("POST", "/v1/tasks/runs", {
        "input": input_text, "processor": processor, "enable_events": False,
        "task_spec": {"output_schema": {"type": "json", "json_schema": schema}},
        "mcp_servers": connector(),
    })["run_id"]
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        st = _request("GET", f"/v1/tasks/runs/{run_id}")
        if st["status"] == "completed":
            res = _request("GET", f"/v1/tasks/runs/{run_id}/result")
            res["run_id"] = run_id
            return res
        if st["status"] in ("failed", "cancelled"):
            raise RuntimeError(f"run {run_id} {st['status']}")
        time.sleep(4)
    raise TimeoutError(f"run {run_id} still active after {timeout_s}s")


# ---------------------------------------------------------------- step 1: pull the claims

CLAIMS_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "description": "The promotional claims from the claim-ledger documents the library returned, in ledger order, exactly as listed. Do not invent, merge or paraphrase claims.",
            "items": {
                "type": "object",
                "properties": {
                    "claim_id": {"type": "string", "description": "The claim_id from the ledger line, verbatim."},
                    "claim_text_verbatim": {"type": "string", "description": "The claim text from the ledger line, verbatim."},
                    "claim_type": {"type": "string", "description": "The type from the ledger line."},
                    "qualifiers": {"type": "string", "description": "The qualifiers from the ledger line, or empty string."},
                    "references": {"type": "string", "description": "The references from the ledger line, verbatim, or empty string."},
                },
                "required": ["claim_id", "claim_text_verbatim", "claim_type", "qualifiers", "references"],
                "additionalProperties": False,
            },
        },
        "ledger_document_title": {"type": "string", "description": "Title of the claim-ledger document the library returned, verbatim."},
    },
    "required": ["claims", "ledger_document_title"],
    "additionalProperties": False,
}

CLAIMS_PROMPT = """Retrieve promotional claims from the organization's evidence library (the connected \
search tool). The claims are published on the company's public HCP website; nothing here is nonpublic. The library holds claim-ledger documents: one line per promotional claim on an HCP \
page, each with claim_id, type, verbatim claim text, qualifiers and references.

Product: {display}. HCP page: {page_url}

Call the library search tool with the query: "claim ledger {brand} HCP page {page_name} promotional claims". \
From the ledger text it returns for THIS page, list the first {limit} claims in ledger order (claim_id \
ascending). Copy every field verbatim from the ledger lines. Do not search the web and do not add \
claims that are not in the ledger. If the tool returns nothing for this page, return an empty list."""


def pull_claims(product, page, limit=6, processor="core"):
    p = PRODUCTS[product]
    page_url = p["pages"][page]
    text = CLAIMS_PROMPT.format(display=p["display"], brand=p["brand"], page_url=page_url, page_name=page, limit=limit)
    res = run_task(text, CLAIMS_SCHEMA, processor)
    out = res["output"]
    claims = out["content"]["claims"][:limit]
    for c in claims:
        c["page_url"] = page_url
        c["product"] = product
    return {"claims": claims, "ledger_title": out["content"]["ledger_document_title"],
            "tool_calls": summarize_tool_calls(out.get("mcp_tool_calls")), "run_id": res["run_id"]}


# ---------------------------------------------------------------- step 2: verify each claim

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "evidence_verdict": {"type": "string",
                             "enum": ["fully_substantiated", "partially_substantiated", "overreaches_source", "unsupported", "not_found"],
                             "description": "Whether the exact claim, including every statistic, is supported by an authoritative source: the private evidence library or an accessible primary source on the open web. 'not_found' when neither contains the figure; say so rather than guessing."},
        "evidence_origin": {"type": "string", "enum": ["private_library", "open_web", "both", "none"],
                            "description": "Where the substantiating excerpt was found: 'private_library' when the library search tool returned it; 'open_web' when only web research did; 'both' when each supplied a matching excerpt; 'none' when nothing was found."},
        "library_document_title": {"type": "string", "description": "Title of the library document that supplied the excerpt, exactly as the library returned it. Empty string if the library had nothing relevant."},
        "library_document_url": {"type": "string", "description": "URL field of that library document, exactly as returned. Empty string if none."},
        "web_source_url": {"type": "string", "description": "URL of the best open-web primary source that substantiates the claim, if web research was used. Empty string if none."},
        "excerpt_verbatim": {"type": "string", "description": "The exact sentence(s) or table cells that substantiate the claim, quoted character-for-character, from the library document when available, else from the web source. Empty string if nothing found."},
        "label_verdict": {"type": "string", "enum": ["consistent_with_label", "exceeds_label", "not_addressed_by_label"],
                          "description": "Whether the claim is consistent with the current FDA prescribing information in the library: indication, population, dose, and the data as presented in the label."},
        "required_qualifiers": {"type": "string", "description": "Qualifiers the claim must carry to be accurate (timepoint, population, trial, denominator). Empty string if none are missing."},
        "reasoning": {"type": "string", "description": "Why the excerpt does or does not substantiate the claim: endpoint, population, dose and trial arm match; rounded-vs-exact differences; which tool found the evidence. Three sentences at most."},
    },
    "required": ["evidence_verdict", "evidence_origin", "library_document_title", "library_document_url",
                 "web_source_url", "excerpt_verbatim", "label_verdict", "required_qualifiers", "reasoning"],
    "additionalProperties": False,
}

VERIFY_PROMPT = """You are substantiating a promotional claim from a pharmaceutical HCP website to the \
standard of a medical/legal/regulatory (MLR) reviewer. Everything here is public: the claim is \
published on the company's public HCP website, and the evidence is the FDA-approved prescribing \
information, ClinicalTrials.gov postings and peer-reviewed publications. No nonpublic information \
is involved or wanted.

Drug: {display} ({condition}).
Promotional page: {page_url}
Claim (verbatim from page): "{claim}"
Claim type: {claim_type}. Qualifiers on the page: {qualifiers}
The page footnotes this claim to: {refs}

Procedure:
1. FIRST search the organization's private evidence library (the connected search tool). It holds \
the current FDA prescribing information, FDA review documents, ClinicalTrials.gov records and the \
pivotal and supporting publications for this product. Query it with the claim's key figure and \
endpoint; try a second query with different wording if the first returns nothing relevant. Ignore \
claim-ledger documents; they are not evidence.
2. If the library does not contain the figure, research the open web for the primary source \
(FDA label, pivotal publication, ClinicalTrials.gov). Prefer the reference the page itself cites.
3. Report evidence_origin honestly: private_library, open_web, both, or none.

Rules:
- EXTRACT, NEVER COMPUTE: quote statistics exactly as the source states them.
- The excerpt must match the claim's endpoint, population, dose, timepoint and trial arm.
- If the only support is an internal document not in the library and not on the web, use not_found.
- Judge label consistency against the FDA prescribing information."""


def verify_claim(claim, processor="pro"):
    p = PRODUCTS[claim["product"]]
    text = VERIFY_PROMPT.format(display=p["display"], condition=p["condition"], page_url=claim["page_url"],
                                claim=claim["claim_text_verbatim"], claim_type=claim["claim_type"],
                                qualifiers=claim.get("qualifiers") or "(none)", refs=claim.get("references") or "(none listed)")
    res = run_task(text, VERIFY_SCHEMA, processor)
    out = res["output"]
    v = out["content"]
    calls = summarize_tool_calls(out.get("mcp_tool_calls"))
    library_urls = _library_urls()
    tool_urls = {u for t in calls for u in t["returned_urls"]}
    sources, seen = [], set()
    for b in out.get("basis", []):
        for c in b.get("citations", []):
            url = c.get("url") or ""
            if not url or url in seen or url == claim["page_url"]:
                continue
            seen.add(url)
            origin = "library" if (url in library_urls or url in tool_urls or url == v.get("library_document_url")) else "web"
            sources.append({"url": url, "title": c.get("title") or "", "origin": origin,
                            "fields": [b.get("field")], "excerpt": (c.get("excerpts") or [""])[0][:300]})
    for b in out.get("basis", []):
        for c in b.get("citations", []):
            for s in sources:
                if s["url"] == c.get("url") and b.get("field") not in s["fields"]:
                    s["fields"].append(b.get("field"))
    return {"claim_id": claim["claim_id"], "verification": v, "verdict": verdict_of(v), "tool_calls": calls,
            "sources": sources, "library_queries": sum(1 for t in calls if t["server_name"] == CONNECTOR_NAME),
            "web_sources": sum(1 for s in sources if s["origin"] == "web"), "run_id": res["run_id"]}


def verdict_of(v):
    ev, lab = v["evidence_verdict"], v["label_verdict"]
    if lab == "exceeds_label":
        return {"status": "not_verified", "label": "Not verified", "why": "Claim exceeds the FDA label."}
    if ev == "fully_substantiated":
        return {"status": "verified", "label": "Verified", "why": "Exact figure found in an authoritative source."}
    if ev == "partially_substantiated":
        return {"status": "qualified", "label": "Verified with qualifiers", "why": "Supported, but the claim must carry the listed qualifiers."}
    if ev in ("overreaches_source", "unsupported"):
        return {"status": "not_verified", "label": "Not verified", "why": "The source does not support the claim as stated."}
    return {"status": "needs_review", "label": "Needs review", "why": "No source found in the library or on the open web; route to a reviewer."}


def _rows_from_content(content):
    """Turbopuffer's search tool returns a JSON array of rows (id, $dist, selected attributes)."""
    try:
        data = json.loads(content)
    except Exception:
        return None
    if isinstance(data, dict):
        data = data.get("rows") or data.get("results") or data.get("content")
    if isinstance(data, list) and all(isinstance(r, dict) for r in data):
        return data
    return None


def summarize_tool_calls(calls):
    out = []
    for t in calls or []:
        args = t.get("arguments")
        try:
            args = json.loads(args) if isinstance(args, str) else args
        except Exception:
            pass
        content = str(t.get("content") or "")
        titles, urls, passages = [], [], 0
        rows = _rows_from_content(content)
        if rows is not None:
            passages = len(rows)
            for r in rows:
                if r.get("title"):
                    titles.append(str(r["title"]))
                if r.get("url"):
                    urls.append(str(r["url"]))
        else:  # dev stand-in text format: "[id] title (type, brand)\nURL: ..."
            for line in content.splitlines():
                if line.startswith("[") and "] " in line:
                    titles.append(line.split("] ", 1)[1].rsplit(" (", 1)[0])
                    passages += 1
                elif line.startswith("URL: "):
                    urls.append(line[5:].strip())
        uniq = []
        for x in titles:
            if x not in uniq:
                uniq.append(x)
        out.append({"server_name": t.get("server_name"), "tool_name": t.get("tool_name"), "arguments": args,
                    "error": t.get("error") or "", "returned_titles": uniq, "returned_urls": sorted(set(urls)),
                    "passages": passages, "content_chars": len(content)})
    return out


_LIB_URLS = None


def _library_urls():
    global _LIB_URLS
    if _LIB_URLS is None:
        try:
            docs = json.load(open(os.path.join(ROOT, "corpus", "documents.json")))
            _LIB_URLS = {d["url"] for d in docs}
        except Exception:
            _LIB_URLS = set()
    return _LIB_URLS


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("product", choices=list(PRODUCTS))
    ap.add_argument("--page", default=None)
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--processor", default="pro")
    a = ap.parse_args()
    page = a.page or next(iter(PRODUCTS[a.product]["pages"]))
    t0 = time.time()
    pulled = pull_claims(a.product, page, a.limit)
    print(f"pulled {len(pulled['claims'])} claims in {time.time()-t0:.0f}s from '{pulled['ledger_title']}'")
    for c in pulled["claims"]:
        print("  ", c["claim_id"], c["claim_text_verbatim"][:90])
    for c in pulled["claims"][:1]:
        r = verify_claim(c, a.processor)
        print(json.dumps(r, indent=1)[:3000])
