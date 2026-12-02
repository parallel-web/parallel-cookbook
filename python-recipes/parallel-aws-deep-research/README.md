# Deep Research on AWS: Step Functions + Parallel Webhooks

Run Parallel Deep Research from AWS without polling, without long-running Lambdas, and without paying AWS for idle time: a Step Functions workflow starts a Parallel Task run, **pauses until Parallel's completion webhook wakes it up**, then saves the cited Markdown report to S3.

Deploy with one command (`sam deploy --guided`). There is no hosted demo; the [verification steps](#4-try-it) below run it end to end in your own AWS account.

## What it shows

- **Task API webhooks driving an AWS workflow.** The run is created with a `webhook`, and the `task_run.status` event resumes a Step Functions [callback task](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html#connect-wait-token) (`.waitForTaskToken`).
- **Deep Research as a Markdown report.** `task_spec={"output_schema": {"type": "text"}}` returns a report with inline citations; the recipe adds a deduplicated **Sources** list from the result's `basis`.
- **Production webhook handling.** Standard Webhooks signature verification (HMAC-SHA256, replay window, secret rotation), idempotent handling of duplicate deliveries, and status codes chosen so Parallel's retries do the right thing.
- **A fallback for lost webhooks.** If no webhook arrives before a timeout, the workflow asks Parallel directly, so a job never hangs forever.
- **Serverless on AWS end to end:** API Gateway (HTTP API), Lambda, Step Functions, DynamoDB, S3 and Secrets Manager, in one SAM template.

## Architecture

```
 client ── POST /research ──▶ StartResearch λ ── StartExecution ──▶ ┌──────── Step Functions (Standard) ────────┐
   │       {"topic": "..."}        │ DynamoDB: job "queued"              │                                           │
   │                               ▼                                     │  CreateRunAndWait  (.waitForTaskToken)    │
   │                        202 {research_id}                            │    create_run λ:                          │
   │                                                                     │      1. save task token  → DynamoDB       │
   │                                                                     │      2. task_run.create(webhook=…)  ──────┼──▶ Parallel
   │                                                                     │      3. save run_id      → DynamoDB       │    Task API
   │                                                                     │    …workflow paused, nothing running…     │       │
   │                                                                     │                                           │       │ minutes later
   │                       Webhook λ ◀── POST /webhook (signed) ─────────┼───────────────────────────────────────────┼───────┘
   │                         verify signature, look up token,            │                                           │
   │                         SendTaskSuccess ───────────────────────────▶│  SaveResult  save_result λ:               │
   │                                                                     │    task_run.result → report.md + result.json ──▶ S3
   │                                                                     │    DynamoDB: job "completed"              │
   │                                                                     │                                           │
   │                                                                     │  (timeout → Reconcile: ask Parallel        │
   │                                                                     │   directly; any error → MarkFailed)       │
   │                                                                     └───────────────────────────────────────────┘
   └── GET /research/{id} ──▶ GetResearch λ ──▶ status, plus pre-signed S3 links to the report when done
```

| Path | Lambda | What it does |
| --- | --- | --- |
| `POST /research` | `app.api.start_research` | Validates the request, records the job, starts the workflow. |
| `GET /research/{research_id}` | `app.api.get_research` | Returns status; adds 1-hour pre-signed links to `report.md` and `result.json` when done. |
| `POST /webhook` | `app.webhook.handler` | Verifies the Parallel signature and resumes the waiting workflow. |
| state machine | `app.workflow.*` | `create_run`, `reconcile`, `save_result`, `mark_failed`. |

## Quick Start

### Prerequisites

- An AWS account and credentials for the AWS CLI (`aws sts get-caller-identity` works).
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html), Python 3.12, and [uv](https://docs.astral.sh/uv/) for the tests.
- A Parallel API key and your webhook signing secret (`whsec_...`) from [platform.parallel.ai](https://platform.parallel.ai) (Settings).

### 1. Clone

```bash
git clone https://github.com/parallel-web/parallel-cookbook.git
cd parallel-cookbook/python-recipes/parallel-aws-deep-research
```

### 2. Run the tests (optional, no AWS or Parallel calls)

```bash
uv sync
uv run pytest
```

### 3. Deploy

```bash
openssl rand -hex 32          # copy this: it becomes your AccessToken
sam build
sam deploy --guided
```

`sam deploy --guided` asks for:

| Parameter | Value |
| --- | --- |
| `ParallelApiKey` | your Parallel API key |
| `ParallelWebhookSecret` | your `whsec_...` webhook secret |
| `AccessToken` | the random token you just generated; clients send it as `Authorization: Bearer …` |
| `DefaultProcessor` | `pro-fast` (default) or any processor listed in `template.yaml` |
| `ResearchTimeoutSeconds` | how long to wait for the webhook before checking Parallel directly (default 3600) |
| `WebhookBaseUrl` | leave empty unless the API sits behind a custom domain |

All three secrets are `NoEcho` parameters and are stored in one Secrets Manager secret, never in Lambda environment variables. When the deploy finishes, note the `ApiUrl` output.

### 4. Try it

```bash
cp .env.example .env          # then set API_URL (the ApiUrl output) and ACCESS_TOKEN

# A cheap smoke test first, then a real deep research run:
uv run python scripts/research.py start "What changed in the EU AI Act timeline in 2026?" --processor lite
uv run python scripts/research.py start "Compare AWS Step Functions, Temporal and Inngest for long-running AI agent workflows"
uv run python scripts/research.py wait rsch_...   # polls our API (not Parallel) and saves report.md
```

Or with curl:

```bash
curl -s -X POST "$API_URL/research" -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "content-type: application/json" -d '{"topic": "Your research question", "processor": "pro-fast"}'
curl -s "$API_URL/research/rsch_..." -H "Authorization: Bearer $ACCESS_TOKEN"
```

Open the execution in the Step Functions console to watch it sit in `CreateRunAndWait` and move on the moment the webhook lands.

### 5. Clean up

```bash
aws s3 rm "s3://$(aws cloudformation describe-stacks --stack-name <your-stack> \
  --query "Stacks[0].Outputs[?OutputKey=='ReportsBucketName'].OutputValue" --output text)" --recursive
sam delete
```

## How it works

### Why a callback task instead of polling

Deep Research runs take minutes, and the longest ones can run for most of an hour. A Lambda function can run for at most 30 minutes, and a polling loop (`Wait` → check → `Wait`) spends state transitions and Lambda invocations to learn "not yet" over and over. With `.waitForTaskToken`, Step Functions hands `create_run` a **task token** and then waits. Standard workflows bill per state transition, not per second, and no Lambda runs while the workflow waits, so waiting costs nothing on the AWS side. When Parallel's webhook arrives, the webhook Lambda calls `SendTaskSuccess` with that token and the workflow continues.

### Finding the waiting workflow from a webhook

A webhook only tells us *which run* finished. Two details connect it back to the workflow:

1. `create_run` passes `metadata={"research_id": ...}` when creating the run. The webhook payload's `data` is the full Task Run object, metadata included, so the webhook Lambda can look up the DynamoDB item directly, without a secondary index.
2. The **task token** lives in that DynamoDB item, not in Parallel metadata: tokens can be up to 1,024 characters and Parallel metadata values are capped at 512.

`create_run` saves the token *before* creating the run and saves the `run_id` right after. If a very fast run's webhook ever beats that second write, the webhook answers `503` and Parallel's retry (5 seconds later, with exponential backoff) succeeds.

### Webhook status codes are part of the design

Parallel retries any non-2xx response for about a day, so the handler picks codes on purpose:

| Situation | Response | Why |
| --- | --- | --- |
| Bad or missing signature | `401` | Never act on unsigned input. |
| Run ID not saved yet (race) | `503` | Ask for the retry that will succeed. |
| Unexpected error (for example throttling) | `500` | Same: a retry is what we want. |
| Duplicate delivery, unknown job, non-terminal status | `200` | Acknowledge so Parallel stops retrying. |

Duplicates are expected: after resuming the workflow the handler deletes the token, and if Step Functions reports the token as already used (`TaskTimedOut` / `InvalidToken`), the event is acknowledged without doing anything.

The signature check follows [Standard Webhooks](https://github.com/standard-webhooks/standard-webhooks): HMAC-SHA256 over `webhook-id.webhook-timestamp.body` using the **raw** request bytes (never re-serialized JSON), a 5-minute replay window, constant-time comparison, and support for several `v1,` signatures during secret rotation.

### Never pay for a run twice

Step Functions may retry `CreateRunAndWait` after a Lambda service error. A retry gets a new task token, so `create_run` checks DynamoDB first: if a run already exists it adopts it and stores the new token instead of creating a second run. If that run already finished, it resumes the workflow itself.

### When the webhook never comes

`CreateRunAndWait` has a timeout (`ResearchTimeoutSeconds`). On `States.Timeout` the workflow moves to `Reconcile`, which calls `task_run.retrieve` and raises `StillRunning` while the run is active; the state machine retries that error every 5 minutes for up to an hour. Webhooks are the fast path; reconcile is the safety net.

### Keep big payloads out of the state machine

Step Functions caps state input and output at 256 KB, and a Deep Research report with its citations can be larger. Only IDs and S3 keys travel through the workflow. `save_result` fetches the result with `task_run.result(run_id)` and writes `report.md` (rendered Markdown) and `result.json` (the raw result, including the full `basis`) to a private, encrypted S3 bucket.

### Security notes

- Public routes are protected by a bearer token checked in constant time. For multi-user production use, swap it for an IAM or JWT authorizer on the HTTP API.
- The webhook route is public by necessity; the signature check is its authentication, and it fails closed if the secret is missing.
- The S3 bucket blocks all public access; reports are shared through short-lived pre-signed URLs.
- Lambdas get least-privilege policies per function. `states:SendTaskSuccess` and `SendTaskFailure` cannot be scoped to a resource in IAM; the task token itself identifies the task.

### Costs

Each job makes one Parallel Task run, billed by processor (see [Parallel pricing](https://parallel.ai/pricing)); use `--processor lite` for cheap smoke tests. On AWS a job is a handful of Lambda invocations, a few Step Functions state transitions, a few DynamoDB writes and two S3 objects.

## Project layout

```
template.yaml          SAM template: API, Lambdas, state machine, table, bucket, secret
src/app/api.py         POST /research, GET /research/{research_id}
src/app/webhook.py     POST /webhook
src/app/workflow.py    create_run, reconcile, save_result, mark_failed
src/app/webhook_verify.py  Standard Webhooks signature verification (stdlib only)
src/app/report.py      Task result → Markdown report with a Sources list
scripts/research.py    Command-line client for a deployed stack (stdlib only)
tests/                 53 offline tests (moto for DynamoDB/S3, fakes for Step Functions and Parallel)
```

## License

MIT. See [LICENSE](LICENSE).
