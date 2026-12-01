/**
 * Retunes existing monitors in place to the cadence and processor set in
 * monitor-configs.ts, using POST /v1/monitors/{id}/update. Monitor IDs and
 * event history are kept, so there is nothing to recreate or clean up.
 *
 *   event-stream monitors (src/data/monitors.json):  each def's frequency + processor
 *   snapshot monitors (src/data/snapshot-monitors.json): SNAPSHOT_FREQUENCY + SNAPSHOT_PROCESSOR
 *
 * Dry run by default; pass --apply to send the updates.
 *
 * Usage: PARALLEL_API_KEY=xxx npx tsx scripts/retune-monitors.ts [--apply]
 */

import * as fs from "fs";
import { MONITOR_DEFS, SNAPSHOT_FREQUENCY, SNAPSHOT_PROCESSOR } from "./monitor-configs";

const API_KEY = process.env.PARALLEL_API_KEY;
if (!API_KEY) { console.error("Set PARALLEL_API_KEY"); process.exit(1); }

const BASE_URL = "https://api.parallel.ai";
const APPLY = process.argv.includes("--apply");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

interface Target { monitorId: string; label: string; frequency: string; processor: string }

function readJson<T>(path: string): T {
  return fs.existsSync(path) ? (JSON.parse(fs.readFileSync(path, "utf-8")) as T) : ({} as T);
}

function targets(): Target[] {
  const out: Target[] = [];

  const events = readJson<Record<string, { monitorId: string }>>("./src/data/monitors.json");
  for (const def of MONITOR_DEFS) {
    const monitorId = events[def.id]?.monitorId;
    if (monitorId) out.push({ monitorId, label: def.id, frequency: def.frequency, processor: def.processor });
  }

  const snapshots = readJson<Record<string, { monitorId: string; facilityName: string }>>(
    "./src/data/snapshot-monitors.json"
  );
  for (const [idx, snap] of Object.entries(snapshots)) {
    if (snap.monitorId) {
      out.push({
        monitorId: snap.monitorId,
        label: `snapshot ${idx} ${snap.facilityName}`,
        frequency: SNAPSHOT_FREQUENCY,
        processor: SNAPSHOT_PROCESSOR,
      });
    }
  }
  return out;
}

async function main() {
  const all = targets();
  console.log(`${all.length} monitors with IDs in src/data/\n`);

  let changed = 0, unchanged = 0, failed = 0;
  for (const t of all) {
    const res = await fetch(`${BASE_URL}/v1/monitors/${t.monitorId}`, { headers: { "x-api-key": API_KEY! } });
    if (!res.ok) {
      console.error(`  ✗ ${t.label}: GET ${res.status}`);
      failed++;
      continue;
    }
    const current = await res.json();

    const body: Record<string, string> = {};
    if (current.frequency !== t.frequency) body.frequency = t.frequency;
    if (current.processor !== t.processor) body.processor = t.processor;
    if (Object.keys(body).length === 0) { unchanged++; continue; }

    const from = `${current.frequency}/${current.processor}`;
    const to = `${t.frequency}/${t.processor}`;
    if (!APPLY) {
      console.log(`  ${t.label}: ${from} -> ${to}`);
      changed++;
      continue;
    }

    const upd = await fetch(`${BASE_URL}/v1/monitors/${t.monitorId}/update`, {
      method: "POST",
      headers: { "x-api-key": API_KEY!, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (upd.ok) {
      console.log(`  ✓ ${t.label}: ${from} -> ${to}`);
      changed++;
    } else {
      console.error(`  ✗ ${t.label}: update ${upd.status} ${(await upd.text()).slice(0, 150)}`);
      failed++;
    }
    await sleep(200);
  }

  console.log(
    `\n${APPLY ? "Updated" : "Would update"}: ${changed}, already current: ${unchanged}, failed: ${failed}` +
      (APPLY ? "" : "\nDry run. Pass --apply to send the updates.")
  );
}

main().catch((e) => { console.error(e); process.exit(1); });
