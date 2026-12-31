import { writeFileSync } from "node:fs";

// The subset of Parallel's TaskRunResult needed for a review.
type TaskResult = {
  run: { status: string };
  output: {
    type: string;
    basis: { field: string; citations?: { url: string }[] }[];
  };
};
type Snapshot = { fields: { field: string; urls: string[] }[] };

export function snapshot(result: TaskResult): Snapshot {
  if (result?.run?.status !== "completed" || result.output?.type !== "json") {
    throw new Error("Provide a completed Task result with JSON output.");
  }
  const basis = result.output.basis;
  if (!Array.isArray(basis) || basis.length < 1 || basis.length > 20) {
    throw new Error("Expected 1–20 entries in output.basis.");
  }
  const fields = basis.map(row => {
    const citations = row?.citations === undefined ? [] : row.citations;
    if (!Array.isArray(citations) || citations.length > 16) {
      throw new Error("Expected at most 16 citations per field.");
    }
    return { field: row?.field, urls: citations.map(c => c?.url) };
  });
  indexSources(fields); // Reject bad data before saving a worker input.
  return { fields };
}

function indexSources(fields: Snapshot["fields"]) {
  if (!Array.isArray(fields) || fields.length < 1 || fields.length > 20) {
    throw new Error("Expected 1–20 fields.");
  }
  const names = new Set<string>();
  const sources = new Map<string, number>();
  fields.forEach(({ field, urls }, i) => {
    if (typeof field !== "string" || !/^[a-zA-Z0-9_.-]{1,80}$/.test(field)) {
      throw new Error("Expected a short field name or dotted path.");
    }
    if (names.has(field)) throw new Error("Duplicate basis field. Review the result.");
    names.add(field);
    if (!Array.isArray(urls) || urls.length > 16) throw new Error("Invalid URL list.");
    for (const url of urls) {
      const page = typeof url === "string" && url.length <= 512 ? URL.parse(url) : null;
      if (!page || page.protocol !== "https:" || page.username || page.password ||
          !/^https:\/\/[^/]/.test(url) || /[^!-~]|["\\]/.test(url)) {
        throw new Error("Missing or invalid citation URL. Use public HTTPS links.");
      }
      sources.set(url, (sources.get(url) ?? 0) | (1 << i));
    }
  });
  if (sources.size > 96) throw new Error("At most 96 distinct URLs per review.");
  return sources;
}

export function readingList({ fields }: Snapshot) {
  const sources = [...indexSources(fields)];
  const target = sources.reduce((mask, [, covered]) => mask | covered, 0);
  const cost = new Uint8Array(target + 1).fill(255);
  const previous = new Uint32Array(target + 1);
  const choice = new Uint8Array(target + 1);
  cost[0] = 0;

  // Each bit represents a field. Adding a page can only move to a larger
  // mask or stay put, so one forward pass finds a minimum-page cover.
  for (let seen = 0; seen < target; seen++) {
    if (cost[seen] === 255) continue;
    for (let i = 0; i < sources.length; i++) {
      const next = seen | sources[i][1];
      if (cost[seen] + 1 < cost[next]) {
        cost[next] = cost[seen] + 1;
        previous[next] = seen;
        choice[next] = i;
      }
    }
  }

  const pages = [];
  for (let seen = target; seen; seen = previous[seen]) {
    const [url, mask] = sources[choice[seen]];
    const covered = fields.filter((_, i) => mask & (1 << i)).map(row => row.field);
    pages.push({ url, fields: covered });
  }
  const uncited = fields.filter(row => !row.urls.length).map(row => row.field);
  return { pages: pages.reverse(), uncited };
}

async function readResult(): Promise<TaskResult> {
  const chunks: Buffer[] = [];
  let bytes = 0;
  for await (const chunk of process.stdin) {
    bytes += chunk.length;
    if (bytes > 4 * 1024 * 1024) throw new Error("Task result exceeds 4 MiB.");
    chunks.push(chunk);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new Error("Expected one Task result as JSON on stdin.");
  }
}

if (import.meta.main) {
  const args = process.argv.slice(2);
  if (args.length > 1 || (args.length && args[0] !== "--prepare")) {
    throw new Error("Usage: node review.mts [--prepare] < result.json");
  }
  const input = snapshot(await readResult());
  if (args.length) {
    writeFileSync("review-input.json", JSON.stringify(input), { flag: "wx", mode: 0o600 });
    console.log("Prepared review-input.json. Check it before saving a job.");
  } else {
    console.log(JSON.stringify(readingList(input), null, 2));
  }
}
