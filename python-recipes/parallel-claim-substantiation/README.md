# Claim Substantiation

Verify a pharma HCP page's promotional claims against the company's own evidence library in
Turbopuffer first and the open web second, with the research chain and verbatim evidence on
every verdict. Live demo: [claim-substantiation.paralleldemos.com](https://claim-substantiation.paralleldemos.com)

Pick a product (Nurtec ODT or Velsipity) and an HCP page. One Task run pulls the page's
promotional claims from a Turbopuffer namespace, then one Task run per claim verifies it to the
standard of a medical/legal/regulatory (MLR) reviewer. Each claim ends with a verdict (Verified ·
Verified with qualifiers · Not verified · Needs review), the excerpt quoted character for
character and tagged by origin, the FDA label check, the qualifiers the claim must carry, and the
chain of Turbopuffer queries and open-web sources that produced it. The page shows per-claim time
to a cited answer, the end-to-end clock, and list-price cost.

## What it shows

- **Task API with a data connector.** Every run names the Turbopuffer connector in
  `mcp_servers`. No credentials travel with the request: an org admin saves the Turbopuffer key,
  namespace and region once in Settings → Data connections, and Parallel attaches them at tool
  setup. Private retrieval and open-web research happen inside one run.
- **Provenance you can read.** Every library query comes back in `output.mcp_tool_calls`
  (arguments, returned rows). Facts from the library and from the web are cited per field in
  `output.basis`. The page draws both as a research chain, library hops in blue, web hops in orange.
- **Claims live in the namespace too.** The ledger of each page's claims is stored as documents
  alongside the evidence, so step one is a retrieval, not a scrape.
- **Honest verdicts.** Extract, never compute: figures are quoted as the source states them. A
  claim nothing supports says Needs review; nothing is guessed.

## Architecture

```text
public/index.html            the page: product picker, live flow with a clock, verdict ledger
api/substantiate.py          Vercel function: POST, streams NDJSON events for one run
api/config.py                Vercel function: claim cap and processors (public mode)
runs.py                      one substantiation as a stream of events; rate limits
substantiate.py              the integration: prompts, schemas, source classification, verdicts
server.py                    the same handlers as a local stdlib server
corpus/evidence_library.jsonl  1,437 chunks of public evidence plus the claim ledgers
scripts/upload_to_turbopuffer.py  loads the corpus into a namespace with native embeddings
```

```text
Pick product + page
  └─▶ Task run (core)  ──turbopuffer.search──▶  claim ledger chunks  ──▶  N claims
        └─▶ N Task runs (pro), in parallel
              ├─ turbopuffer.search × 2-4   (FDA label, CT.gov record, pivotal publication…)
              ├─ open-web research           (only when the library lacks the figure)
              └─ typed verdict + verbatim excerpt + label check + basis citations
                    └─▶ NDJSON event ──▶ page updates the row and the ledger card
```

## Quick Start

1. **Load the library.** Create a Turbopuffer namespace from the corpus. The script uses
   Turbopuffer native embeddings, so no embedding provider is needed:

   ```bash
   export TURBOPUFFER_API_KEY=tpuf_...
   export TURBOPUFFER_REGION=aws-us-west-2
   export TURBOPUFFER_NAMESPACE=parallel-life-sciences-evidence
   python3 scripts/upload_to_turbopuffer.py          # 15 batches, a few minutes
   python3 scripts/upload_to_turbopuffer.py --check  # schema + a BM25 test query
   ```

2. **Connect it to Parallel.** In the Parallel platform, Settings → Data connections →
   turbopuffer: save the Turbopuffer API key, the namespace and the region for your org.

3. **Run.** No third-party Python packages.

   ```bash
   cp .env.example .env     # PARALLEL_API_KEY from that org
   ./start.sh               # http://127.0.0.1:8870
   ```

   `substantiate.py` is the integration on its own: `python3 substantiate.py nurtec --page acute-efficacy --limit 4`.

4. **Deploy (optional).** `vercel.json` serves `public/` and runs `api/*.py` as functions with a
   300 s limit. Set `PARALLEL_API_KEY` (Sensitive) and `PUBLIC_MODE=1` in the project.

## How it works

**Two prompts, two schemas.** The claims pull asks the processor to call the library's `search`
tool once with a fixed query and copy the ledger lines verbatim into a typed list. Verification
tells the processor to search the library first, try a second wording if the first returns
nothing relevant, and only then research the open web, reporting `evidence_origin` as
`private_library`, `open_web`, `both` or `none`. Both prompts state that every input is public
(the claims sit on a public HCP site, the evidence is FDA labels, ClinicalTrials.gov and
peer-reviewed papers); this matters for orgs with Task-input screening turned on.

**Processor choice.** `core` allows one connector call per run, which is exactly what the claims
pull needs. Verification runs on `pro`, which may call the connector several times; the runs
here averaged two to four library queries per claim.

**Classifying sources.** A basis citation counts as a library source when its URL matches a
corpus document, appeared in a connector result, or equals the document the verdict names;
everything else is open web. Turbopuffer's `search` tool returns JSON rows (`id`, `$dist`,
selected attributes); the parser also accepts a plain-text format so a local stand-in server
can be used before a namespace exists.

**Verdict mapping.** `fully_substantiated` → Verified; `partially_substantiated` → Verified with
qualifiers (the required qualifiers are listed); `overreaches_source` or `unsupported`, or a
claim that exceeds the FDA label → Not verified; `not_found` → Needs review. Nothing auto-commits
a claim that fails.

**Public mode.** `PUBLIC_MODE=1` caps a run at four claims on `pro` and limits runs per IP
(4 per 10 minutes) and per instance per day (150). Limits are in memory per instance: a
backstop, not an exact quota. A run costs about $0.03 plus $0.10 per claim at list price.

**What varies.** Run time is set by the Task API, not the app: four claims took 100 to 130
seconds end to end in the runs recorded here, with 20 to 50 seconds per claim once the ledger
was pulled.

## The corpus

All public documents: FDA labels and DailyMed SPL, the FDA medical review, ClinicalTrials.gov
records, and the pivotal and supporting publications for the two products, chunked at about
1,700 characters, plus one claim-ledger document per HCP page. `corpus/documents.json` lists the
45 source documents. Nothing in this recipe is customer data.

## License

MIT
