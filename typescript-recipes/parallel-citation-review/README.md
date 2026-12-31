# Review a Parallel Task result with fewer tabs

Choose the fewest source pages that let you check at least one citation for each cited field in a completed JSON Task result.

## What it shows

A research agent returned six cited fields about SQLite and one latency estimate without a citation. Opening the most frequently cited page first would take three tabs. The exact answer takes two. You still need to read the pages and judge the claims.

## Architecture

`Task result → output.basis → field and URL pairs → reading list + uncited fields`

Use the direct command for a small report. For a larger review on one persistent machine, you can save the input and run the same calculation from a separate process. A restarted app can check the saved job without repeating the research or waiting for the calculation in a request handler.

## Quick start

From the repository root with Node 24.24+ on the 24 line or 26.15.1+ on the 26 line, run the synthetic example. It needs no packages, keys or API calls.

```sh
cd typescript-recipes/parallel-citation-review
node --test review.test.mts
node review.mts < sample.json
```

Expect `wal.html` and `lockingv3.html` under `pages`, with `measured_latency` under `uncited`. No pages are fetched.

For your own report, save the JSON returned by an existing `client.taskRun.result(runId)` call outside the checkout. Use a completed, approved public result. Substitute that file for `sample.json`. The [sample](sample.json) contains only the fields this recipe reads from the [TypeScript SDK result](https://github.com/parallel-web/parallel-sdk-typescript/blob/e6aac4065cbacb0869d9068801bb6f1ae9d8ac64/src/resources/task-run.ts#L595-L606).

### Save a larger review for a worker

**Already saved a job or missed the reply?** Go straight to [check the saved review](#check-the-saved-review) in the original folder. Keep the same Node version, code, disk, input and ID.

In a fresh private copy, install the locked local worker and prepare the input. Skip the generator's generic demo. Review `first-job/job.json`, `review.mts` and `review-input.json` before proceeding. Preparation refuses to overwrite the file. It retains field names and exact URLs, which may include query strings. Leave private links and tokens out.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run init-worker
node review.mts --prepare < sample.json
```

The module check imports the code with your normal permissions. Once it succeeds, save one request. You can close the terminal after saving it.

```sh
node first-job/worker.mjs check-module
node first-job/worker.mjs request review-1 --input-file review-input.json
```

### Check the saved review

```sh
node first-job/worker.mjs confirm review-1 --input-file review-input.json
```

Read the JSON status. On `succeeded`, skip to the result. On `conflict`, missing state or any error, stop and check the original ID, input and queue. Only for an approved `pending` request with no active worker, run the calculation in a separate terminal on the same machine.

```sh
node first-job/worker.mjs work-checked review-1 --input-file review-input.json
```

After a lost reply, use `confirm` again. Once it shows `succeeded`, read the stored answer.

```sh
node first-job/worker.mjs result-checked review-1 --input-file review-input.json
```

Keep `first-job/` private. The local SQLite queue stores inputs and results. An interrupted calculation can run again, so keep the function free of side effects.

## How it works

Each distinct URL covers a set of fields. The solver uses one bit per field and records the fewest pages needed to reach each combination. Adding a page only sets bits, so a single forward pass suffices. With 20 fields and 96 URLs, there can be over 100 million combinations of a state and a page to consider. This exponential growth is why the recipe caps the input and offers a worker.

- Up to 4 MiB of JSON, 1–20 unique basis fields, 16 citations per field and 96 distinct URLs. Field names use up to 80 letters, digits, underscores, dots or hyphens. Dotted list paths such as `products.0` stay distinct.
- Use public HTTPS URLs up to 512 printable ASCII characters without spaces or credentials. Exact repeats count once. A malformed citation or duplicate field stops the review.
- Missing or empty citation lists are reported as uncited. An empty `output.basis` leaves no fields to review because the recipe cannot infer missing fields from `output.content`. The selection ignores confidence and excerpts and may omit corroborating sources.

## License

[MIT](LICENSE)
