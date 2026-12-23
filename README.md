<div align="center">

# Parallel Cookbook

**Full-stack recipes, examples, and templates for building with the [Parallel Web APIs](https://docs.parallel.ai).**

[Docs](https://docs.parallel.ai) · [API Reference](https://docs.parallel.ai/api-reference) · [Platform](https://platform.parallel.ai) · [@p0](https://x.com/p0)

</div>

---

The Parallel Cookbook is a curated set of recipes that show how to build with Parallel's web research stack — **Responses**, **Search**, **Extract**, **Task**, **Ingest**, and **MCP**. Each recipe is a working example with a clear way to run or deploy it and prose that explains the design decisions.

> **New here?** Start with the [Vercel Template](typescript-recipes/parallel-vercel-template) (TypeScript) or the [Deep Research notebook](python-recipes/Deep_Research_Recipe.ipynb) (Python) for an end-to-end tour of the platform.

## Contents

- [Quick Start](#quick-start)
- [Recipes by Category](#recipes-by-category)
  - [Templates & Starters](#templates--starters)
  - [Agents & Search](#agents--search)
  - [Discovery & Recommendations](#discovery--recommendations)
  - [Data Enrichment](#data-enrichment)
  - [Realtime Streaming (SSE)](#realtime-streaming-sse)
  - [Scheduled Research & Webhooks](#scheduled-research--webhooks)
  - [Deep Research & Notebooks](#deep-research--notebooks)
  - [Identity & Entity Resolution](#identity--entity-resolution)
  - [Fact Checking](#fact-checking)
  - [Cloud Provider Integrations](#cloud-provider-integrations)
- [Community Examples](#community-examples)
- [Resources & Utilities](#resources--utilities)
- [Machine Quickstart (MCP)](#machine-quickstart-mcp)
- [Contributing](#contributing)

## Quick Start

Get an API key at [platform.parallel.ai](https://platform.parallel.ai), then pick your stack.

**TypeScript / Node**

```bash
npm install parallel-web
```

```ts
import Parallel from "parallel-web";
const client = new Parallel({ apiKey: process.env.PARALLEL_API_KEY });

const result = await client.search({
  mode: "advanced",
  search_queries: ["AI startup funding rounds 2026", "AI startup funding announcements 2026"],
  objective: "Find the latest funding round announcements for AI startups in 2026",
});
console.log(result.results);
```

**Python**

```bash
pip install parallel-web
```

```python
from parallel import Parallel
client = Parallel()  # reads PARALLEL_API_KEY from env

run = client.task_run.create(
    input="What is the latest revenue figure for Anthropic?",
    processor="core",
)
print(run.output)
```

## Recipes by Category

Every recipe in this repo is listed below, grouped by what you're trying to build. Looking for a specific API surface? Search for the badge — `Responses`, `Search`, `Extract`, `Task`, `SSE`, `Webhooks`, `MCP`, `OAuth`, `Ingest`.

### Templates & Starters

Quickstarts and starter projects — copy these first.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Responses API Quickstart**](python-recipes/parallel-responses-quickstart) | Ask a current multi-source question with the OpenAI SDK and print a cited, web-grounded answer from Parallel. | `Responses` | Python · OpenAI SDK | – |
| [**Vercel Template**](typescript-recipes/parallel-vercel-template) | Next.js demo of Search + Extract + Tasks with SSE in a single app. Includes Vercel marketplace integration for one-click API key. | `Search` `Extract` `Task` `SSE` | Next.js · Vercel | [Live](https://parallel-vercel-template-cookbook.vercel.app/) · [![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Fparallel-web%2Fparallel-cookbook%2Ftree%2Fmain%2Ftypescript-recipes%2Fparallel-vercel-template&project-name=parallel-vercel-template&repository-name=parallel-vercel-template&integration-ids=oac_qjiYAM8BTtX0UDS6HEPY97nU) |

### Agents & Search

Agents that use Parallel's Search API as a tool.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Amazon Bedrock web search**](python-recipes/parallel-bedrock-search) | Let Bedrock search the web through Lambda and check the answer against the results. | `Search` `MCP` | Python · AWS SAM | [Deploy](python-recipes/parallel-bedrock-search#deploy) |
| [**Search Agent (Cerebras)**](typescript-recipes/parallel-search-agent-cerebras) | Multi-turn web research agent backed by Cerebras (GPT-OSS / Qwen). Iterative multi-angle searches, full-stack with vanilla JS frontend. | `Search` | Cloudflare Workers · Cerebras · AI SDK | [Live](https://oss.parallel.ai/agent/) |
| [**Search Agent (Groq)**](typescript-recipes/parallel-search-agent-groq) | Llama 4 Maverick agent with measured Search latency, retrieved context, provider-reported tokens, and configurable cost estimates. | `Search` | Cloudflare Workers · Groq · AI SDK | [Live](https://oss.parallel.ai/agent/) |

### Discovery & Recommendations

Find and rank real-world entities from natural-language criteria.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Apartment Finder**](typescript-recipes/parallel-apartment-finder) | Discovers real Bay Area apartment listings with FindAll, enriches each match, and uses Task to verify scam signals. | `FindAll` `Task` | Next.js · Vercel | [Live](https://apartment-finder-web.vercel.app) |

### Data Enrichment

Take a thin input (a name, a domain) and return structured, cited fields.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Supabase Enrichment**](typescript-recipes/parallel-supabase-enrichment) | Real-time enrichment pipeline — INSERT a company, an Edge Function fires a Task, results stream back via Supabase Realtime. | `Task` `Webhooks` | Next.js · Supabase Edge Functions · Postgres | – |
| [**Large-Scale Tasks**](python-recipes/Large_Scale_Tasks_Recipe.py) | Resumable batch runner for CSVs of any size — plan, paced submit at 1,000 runs/request, status, JSONL export with row-level validation. | `Task Group` | Python | – |
| [**Equity Tear Sheets**](python-recipes/parallel-tear-sheets) | Turn a CSV of public companies into cited two-page PDF tear sheets: five focused Task runs per company, a thesis run on their facts, and a research basis page for every field. | `Task Group` | Python · WeasyPrint | – |
| [**Patent Claim Charts**](python-recipes/parallel-claim-charts) | Turn a CSV of patents and products into evidence-of-use claim charts: claim 1 copied verbatim, one Task run of evidence per chart, non-patent prior art, with whole-quote checks and source-supported prior-art dates. | `Extract` `Task Group` | Python · WeasyPrint | – |
| [**Drug Asset Profiles**](python-recipes/parallel-drug-profiles) | Turn a CSV of drugs into cited PDF asset profiles: regulatory status in four regions, the US label copied verbatim, pivotal trials and results, exclusivity and an outlook, with every trial ID, PubMed ID, FDA application and label checked against its registry. | `Task Group` `Data Connectors` `Extract` `Images` | Python · WeasyPrint | – |
| [**Task Group + Temporal**](python-recipes/Task_Group_Temporal_Recipe.py) | Combine Task Groups with Temporal workflow orchestration for enterprise-grade durability. | `Task Group` | Python · Temporal | – |

### Realtime Streaming (SSE)

Stream task progress to a UI in real time.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Tasks Playground (SSE)**](typescript-recipes/parallel-tasks-sse) | Full-featured task manager that exercises every processor (lite → ultra8x) with live SSE events. OAuth 2.1 with PKCE & dynamic client registration. | `Task` `SSE` `OAuth` | Cloudflare Workers · Durable Objects | [Live](https://oss.parallel.ai/tasks-sse/) |

### Scheduled Research & Webhooks

Recurring research, cron jobs, and webhook delivery.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Daily Insights**](typescript-recipes/parallel-daily-insights) | Cron-triggered daily research feed — runs Tasks on a schedule, persists to KV, publishes a public data feed. Includes a `SPEC.md` showing the task spec used. | `Task` `Webhooks` `Cron` | Cloudflare Workers · KV | – |
| [**Vendor Intelligence**](typescript-recipes/parallel-vendor-intelligence) | Researches vendor risk, watches the structured report for changes, and runs follow-up research only when a change crosses the review threshold. | `Task` `Deep Research` `Monitors` | TypeScript · Local scripts | – |
| [**Investor Signals + Sales Enrichment**](python-recipes/parallel-investor-signals) | Track VC funds *you* choose for new AI-native rounds — one daily Monitor per fund, each detection chain-verified by a follow-up Task, scored, CRM-checked, and posted to Slack — plus a cited company-enrichment app. Bring your own watchlist and CRM; includes an `AGENTS.md` one-command setup. | `Task` `Monitors` `Webhooks` `Cron` | Python · FastAPI · React · Vercel | – |
| [**Said & Done**](typescript-recipes/parallel-said-and-done) | What 100 public companies promised investors, on earnings calls and in company releases, and what happened. A Task run per company finds five live promises, a deeper run per promise rebuilds its history, separate AI runs fact-check every outcome, and one Monitor per company triggers update runs after each new call, all driven by webhooks. The reader distinguishes exact quotes, related excerpts and Task summaries. | `Task` `Extract` `Search` `Image Search` `Monitors` `Webhooks` | Next.js · Vercel | [Live](https://earnings-calls.paralleldemos.com) · [![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Fparallel-web%2Fparallel-cookbook%2Ftree%2Fmain%2Ftypescript-recipes%2Fparallel-said-and-done&project-name=parallel-said-and-done&repository-name=parallel-said-and-done) |
| [**City Window**](python-recipes/parallel-city-window) | A 7-inch Raspberry Pi display that shows someone far away your city: its skyline drawn once under the live sky, and an airport-style board of what's open, new and on near you. One ranked Responses API list per city per day, Places for the distance from home, Flights for the fare to visit, kept fresh by an hourly Vercel Cron. | `Responses` `Places` `Flights` `Images` `Task` | Python · Raspberry Pi · Vercel | – |

### Deep Research & Notebooks

Long-running, exploratory research with structured outputs and citations.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Market Analysis Demo**](python-recipes/market-analysis-demo) | Flask app that turns a market-research prompt into a streamed report with email delivery. SSE progress + webhook completion. | `Task` `Deep Research` `SSE` `Webhooks` | Python · Flask · Postgres · Resend | [Live](https://market-analysis-demo.parallel.ai) |
| [**Deep Research Notebook**](python-recipes/Deep_Research_Recipe.ipynb) | Interactive Jupyter walkthrough of Deep Research — text + JSON outputs, citations, confidence scores, webhook patterns. | `Deep Research` `Webhooks` | Jupyter · Python | – |
| [**Due Diligence Agent (Deep Agents)**](python-recipes/parallel-deepagents-due-diligence) | Multi-agent DD on LangChain Deep Agents — five Phase-1 subagents + per-competitor Phase-2 fan-out. `parse_basis` for per-field confidence, `previous_interaction_id` for chained follow-ups, disk-backed workpapers. Validated on Rivian: 14 min, 10 Task calls, 33KB cited memo. | `Task` `Search` | Python · LangChain · Deep Agents | [Sample memo](python-recipes/parallel-deepagents-due-diligence/reports/workpapers/rivian-due-diligence-report.md) |
| [**Shopify Due Diligence (Managed Deep Agents)**](python-recipes/parallel-managed-deepagents-due-diligence) | Dated Shopify financial brief and same-thread follow-up using LangSmith-managed Parallel search, with no Parallel API key. | `Search` `MCP` | Python · Managed Deep Agents · LangSmith | [Sample brief](python-recipes/parallel-managed-deepagents-due-diligence/samples/shopify-brief-2026-09-23.md) |

### Identity & Entity Resolution

Matching real-world entities across sources.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Entity Resolution**](typescript-recipes/parallel-entity-resolution) | Find every social profile for a single person across platforms in one Task. | `Task` `OAuth` | Cloudflare Workers | [Live](https://entity-resolution-demo.parallel.ai) |

### Fact Checking

Claim extraction + verification with cited evidence.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Fact Checker (Cerebras)**](typescript-recipes/parallel-fact-checker-cerebras) | Extracts claims from a passage, runs Search per claim, streams verdicts in real time. | `Search` `Extract` | Cloudflare Workers · Cerebras · AI SDK | – |
| [**Claim Substantiation**](python-recipes/parallel-claim-substantiation) | Verify a pharma HCP page's promotional claims against the company's evidence library in Turbopuffer first and the open web second: a Task run pulls the claims from the namespace, one Task run per claim returns an MLR-style verdict with the verbatim excerpt, the FDA label check and the chain of library queries and web sources behind it. | `Task` `Data Connectors` | Python · Vercel | [Live](https://claim-substantiation.paralleldemos.com) |

### Cloud Provider Integrations

How Parallel composes with cloud AI platforms.

| Recipe | Description | APIs | Stack | Demo |
| --- | --- | --- | --- | --- |
| [**Gemini + Parallel Enrichment**](python-recipes/gemini_ai_demo) | Fill missing company, people, and product details with Gemini and Parallel, using Google’s native SDK. Returns structured records with sources attached. | `Search` | Python · Google Vertex AI | – |
| [**Competitive Analysis**](https://github.com/parallel-web/competitive-analysis-demo) | Web Enrichment + Reddit MCP combined to produce competitive briefs. | `Task` `MCP` | Python | [Live](https://competitive-analysis-demo.parallel.ai/) |

## Community Examples

Built something you want featured? [Open a PR](CONTRIBUTING.md).

| Project | Author | Stack |
| --- | --- | --- |
| [Parallel Spreadsheet](https://github.com/zahidkhawaja/parallel-spreadsheet) | [@chillzaza_](https://x.com/chillzaza_/status/1958005876918292941) | Next.js · TypeScript |
| [Scira (10k+ ⭐)](https://github.com/zaidmukaddam/scira) | [@zaidmukaddam](https://x.com/zaidmukaddam/status/1958583204635439264) | Next.js · Vercel |
| [Based People](https://github.com/janwilmake/basedpeople) | [@janwilmake](https://github.com/janwilmake) | Cloudflare Workers · TypeScript |
| [Tasks via MCP + OAuth](https://github.com/janwilmake/universal-mcp-oauth/tree/main/examples/parallel-tool-calling) | [@janwilmake](https://github.com/janwilmake) | Cloudflare Workers · TypeScript |

## Resources & Utilities

- **[Task Best Practices](task-best-practices.md)** — schema design, processor selection, common pitfalls, source policy.
- **[ADR](ADR.md)** — architectural decisions made while building this cookbook.
- **[task_library_trimmed.json](task_library_trimmed.json)** — curated example task specs for the MCP quickstart below.
- **[typescript-sdk-types.d.ts](typescript-sdk-types.d.ts)** — flattened TypeScript SDK types, useful for ingesting into LLM context.
- **[parallel-flatten](https://github.com/janwilmake/parallel-flatten)** — community utility for flattening Task outputs for easier rendering.

## Machine Quickstart (MCP)

The fastest way to get an LLM building with Parallel is to clone this repo and install [our MCPs](https://docs.parallel.ai/integrations/mcp/getting-started). The **llms.txt MCP** is ideal for asking questions about Parallel — it has full context. The other MCPs let you experiment with our APIs without writing code.

## Contributing

Built something with Parallel? Got an idea for a recipe? See **[CONTRIBUTING.md](CONTRIBUTING.md)** for the submission guide. Quick recipe ideas, design suggestions, and bug reports are welcome as [issues](https://github.com/parallel-web/parallel-cookbook/issues).

---

<div align="center">

Made with [Parallel](https://parallel.ai) · [Docs](https://docs.parallel.ai) · [@p0](https://x.com/p0)

</div>
