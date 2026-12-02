# Python Recipes

This directory contains Python recipes demonstrating different patterns and use cases for the Parallel AI platform.

## Available Recipes

### 🔍 [Deep Research Recipe](./Deep_Research_Recipe.ipynb)

Interactive market research tool using Parallel's Deep Research API

A comprehensive Jupyter notebook that demonstrates how to build an AI-powered market research tool. Features both text and structured JSON outputs with citations, confidence scores, and reasoning. Includes interactive user input collection and shows how to implement webhooks for asynchronous processing.

**Key Features:**

- Interactive market research report generation
- Both text and JSON output formats
- Citation tracking and reasoning
- Webhook integration for scalable processing
- Industry-agnostic flexible research capabilities

### ⚡ [Task Group Temporal Recipe](./Task_Group_Temporal_Recipe.py)

Parallel Task Groups integrated with Temporal workflows

Shows how to combine Parallel's Task Group API with Temporal's workflow orchestration platform. Demonstrates parallel processing of multiple companies to check if they use Looker BI tool, with proper error handling and result aggregation.

**Key Features:**

- Temporal workflow integration
- Parallel task execution using Task Groups
- Structured data processing with confidence scoring
- Asynchronous activity patterns
- Enterprise workflow orchestration

### 📊 [Large Scale Tasks Recipe](./Large_Scale_Tasks_Recipe.py)

Resumable batch processing for large CSVs with Task Groups

One file, four commands: `plan` sizes the job with no API calls, `submit` adds runs 1,000 per request at a steady rate under your quota and checkpoints every run id before the next request, `status` polls group summaries, and `export` streams results to JSONL and checks that every original input row came back exactly once, including rows never submitted. Use one submit process per work directory, and keep the original CSV and task spec unchanged when resuming.

Submission records each batch before sending it and disables SDK retries for non-idempotent POSTs. After an interruption, re-run `submit` to recover the batch by its server-side row metadata. If any rows are missing or duplicated, submission stops: keep `pending.json`, retry later, and manually reconcile the group if it remains unresolved. Do not delete the checkpoint or start those rows in another work directory; the original request may still be creating paid runs. Jobs created before the original-row manifest was introduced require manual reconciliation before reuse.

**Key Features:**

- Paced submission against your Tasks rate limit (runs per minute)
- Interrupted-batch recovery with an append-only run log
- Task Group sharding with `refresh_status=False`
- JSONL export with per-field basis and a validation report
- Notes on what the API will not do (no cancel, rate limit is intake not throughput)

### 📈 [Equity Tear Sheets](./parallel-tear-sheets)

Cited two-page PDF tear sheets for a CSV of public companies

One command turns a CSV of tickers into a PDF per company: profile, four years of reported financials, market data, recent news, signals, a bull and bear case, and a research basis page listing every field's citations, reasoning and confidence. Tested on 23 companies across sectors and reporting currencies.

**Key Features:**

- Five focused Task runs per company in one Task Group, plus a thesis run on their facts
- Source policies per section: SEC filings and company sites for financials, a 90-day window for news
- Derived metrics, headlines and arithmetic cross-checks computed in Python, not researched
- Resumable: interrupted submissions are reconciled before new runs start

### 💊 [Drug Asset Profiles](./parallel-drug-profiles)

Cited PDF asset profiles for a CSV of drugs

One command turns a CSV of drugs into a PDF per drug. Each covers regulatory status in the US, EU, China and Japan; the US label's Indications and Usage section, copied word for word; pivotal trials and their published results; ongoing trials; US exclusivity and Medicare coverage; an outlook; and an official product photo. A research basis page lists every field's citations, reasoning and confidence.

**Key Features:**

- Six focused Task runs per drug, using the free ClinicalTrials.gov, PubMed, ChEMBL and CMS Coverage Data Connectors, plus an outlook run on their facts
- Source policies per section: regulator sites only for approvals, a 12-month window for news
- Every NCT ID, PubMed ID, FDA application and DailyMed label checked against its public registry in Python
- Images API product photos, kept only if they come from the sponsor, a press wire or a regulator

### ☁️ [Deep Research on AWS](./parallel-aws-deep-research)

Step Functions waits for a Parallel webhook, then saves the cited report to S3

One SAM template deploys an HTTP API, Lambdas, a Step Functions workflow, DynamoDB and S3. `POST /research` starts a workflow that creates a Deep Research run with a webhook, then pauses in a callback task (`.waitForTaskToken`) until the signed `task_run.status` event resumes it. No Lambda runs while it waits, and Step Functions bills per state transition, not for time spent waiting. The Markdown report and raw result land in a private S3 bucket.

**Key Features:**

- Step Functions callback pattern driven by Task API webhooks, with run metadata linking each event to its workflow
- Standard Webhooks signature verification, duplicate-safe handling and retry-aware status codes
- A reconcile step that asks Parallel directly if a webhook never arrives
- Retries never start a second paid run; only IDs and S3 keys pass through the state machine
- 53 offline tests with moto and fakes, no AWS or Parallel calls

## Getting Started

Each recipe includes detailed setup instructions and dependencies. Install the Parallel Python SDK to get started:

```bash
pip install parallel-web
```

Set your API key as an environment variable:

```bash
export PARALLEL_API_KEY="your_api_key_here"
```
