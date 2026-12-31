import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { readingList, snapshot } from "./review.mts";

const sample = JSON.parse(readFileSync(new URL("./sample.json", import.meta.url), "utf8"));

test("chooses two focused pages even though the overview covers four fields", () => {
  const result = readingList(snapshot(sample));
  assert.deepEqual(result, {
    pages: [
      { url: "https://www.sqlite.org/wal.html", fields: ["wal.readers", "wal.writers", "wal.sidecars"] },
      { url: "https://www.sqlite.org/lockingv3.html", fields: ["rollback.readers", "rollback.writers", "rollback.hot_journals"] },
    ],
    uncited: ["measured_latency"],
  });
});

function task(...basis: unknown[]) {
  const result = structuredClone(sample);
  result.output.basis = basis;
  return result;
}

test("counts a repeated citation once and drops excerpts and reasoning", () => {
  const url = "https://example.org/source";
  const input = snapshot(task({
    field: "items.0", citations: [{ url, excerpts: ["text"] }, { url }], reasoning: "why",
  }));
  assert.deepEqual(input, { fields: [{ field: "items.0", urls: [url, url] }] });
  assert.deepEqual(readingList(input).pages, [{ url, fields: ["items.0"] }]);
  assert.deepEqual(readingList(snapshot(task({ field: "total" }))), {
    pages: [], uncited: ["total"],
  });
});

test("stops before saving ambiguous or oversized reviews", () => {
  const field = "total";
  assert.throws(() => snapshot(task({ field }, { field })), /Duplicate/);
  for (const url of [undefined, "unknown", "http://example.org"]) {
    assert.throws(() => snapshot(task({ field, citations: [{ url }] })), /citation URL/);
  }
  assert.throws(() => snapshot(task(...Array(21).fill({ field }))), /1–20/);
  const rows = Array.from({ length: 7 }, (_, i) => ({
    field: String(i),
    citations: Array.from({ length: 14 }, (_, j) => ({ url: `https://example.org/${i}/${j}` })),
  }));
  assert.throws(() => snapshot(task(...rows)), /96 distinct/);
});
