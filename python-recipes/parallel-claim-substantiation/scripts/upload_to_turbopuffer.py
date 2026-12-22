"""Load corpus/evidence_library.jsonl into a Turbopuffer namespace. Stdlib only.

Uses Turbopuffer native embeddings: the `text` attribute gets `embed` in the schema, so
Turbopuffer embeds every chunk on write and no embedding provider is needed. `text` also
gets BM25 full-text search. The other fields are stored as filterable attributes.

    export TURBOPUFFER_API_KEY=tpuf_...
    export TURBOPUFFER_REGION=aws-us-west-2          # https://turbopuffer.com/docs/regions
    export TURBOPUFFER_NAMESPACE=parallel-life-sciences-evidence
    python3 pipeline/upload_to_turbopuffer.py                  # upload
    python3 pipeline/upload_to_turbopuffer.py --dry-run        # validate batches only
    python3 pipeline/upload_to_turbopuffer.py --check          # count rows after upload

Model default: nvidia/nemotron-3-embed-8b (the model Turbopuffer's own quickstart uses;
check it is offered in your region: https://turbopuffer.com/docs/embedding#models).
Override with --model. Re-running upserts by id, so it is safe to repeat.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "corpus", "evidence_library.jsonl")
ATTRS = ["doc_id", "chunk_index", "drug", "brand", "generic", "condition", "source_type", "title", "url", "text"]


def schema(model):
    return {
        "id": "string",
        "text": {"type": "string", "full_text_search": True, "embed": {"model": model}},
        "title": {"type": "string", "full_text_search": True},
        "doc_id": {"type": "string"},
        "chunk_index": {"type": "uint"},
        "drug": {"type": "string"},
        "brand": {"type": "string"},
        "generic": {"type": "string"},
        "condition": {"type": "string"},
        "source_type": {"type": "string"},
        "url": {"type": "string"},
    }


def request(method, url, key, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"{method} {url} -> HTTP {e.code}: {detail}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--batch", type=int, default=100)
    ap.add_argument("--model", default="nvidia/nemotron-3-embed-8b")
    a = ap.parse_args()

    rows = [json.loads(l) for l in open(CORPUS) if l.strip()]
    docs = [{k: r[k] for k in ["id"] + ATTRS} for r in rows]
    print(f"{len(docs)} chunks from {CORPUS}")
    if a.dry_run:
        bad = [d for d in docs if not d["text"].strip() or len(d["id"]) > 64]
        print(f"schema: {json.dumps(schema(a.model))}")
        print(f"batches of {a.batch}: {(len(docs) + a.batch - 1) // a.batch}; invalid rows: {len(bad)}")
        return

    key, region, ns = (os.environ.get(k) for k in ("TURBOPUFFER_API_KEY", "TURBOPUFFER_REGION", "TURBOPUFFER_NAMESPACE"))
    if not (key and region and ns):
        sys.exit("Set TURBOPUFFER_API_KEY, TURBOPUFFER_REGION and TURBOPUFFER_NAMESPACE.")
    base = f"https://{region}.turbopuffer.com"

    if a.check:
        meta = request("GET", f"{base}/v1/namespaces/{ns}/metadata", key)
        print(json.dumps(meta, indent=1)[:2000])
        q = request("POST", f"{base}/v2/namespaces/{ns}/query", key, {
            "rank_by": ["text", "BM25", "pain freedom at 2 hours placebo"], "top_k": 3,
            "include_attributes": ["title", "url", "source_type"]})
        print(json.dumps(q.get("rows"), indent=1)[:1500])
        return

    t0 = time.time()
    tokens = 0
    for i in range(0, len(docs), a.batch):
        batch = docs[i:i + a.batch]
        body = {"upsert_rows": batch, "distance_metric": "cosine_distance"}
        if i == 0:
            body["schema"] = schema(a.model)
        res = request("POST", f"{base}/v2/namespaces/{ns}", key, body)
        tokens += res.get("embedding_tokens") or 0
        print(f"  {i + len(batch):>5}/{len(docs)}  {res.get('status', res)}  "
              f"embed {res.get('embedding_ms', '?')}ms  {time.time() - t0:.0f}s", flush=True)
    print(f"done: {len(docs)} chunks, {tokens:,} embedding tokens, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
