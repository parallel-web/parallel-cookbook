#!/usr/bin/env python3
"""Tiny client for the deployed stack (standard library only).

    python scripts/research.py start "Your research question" [--processor pro-fast]
    python scripts/research.py status rsch_...
    python scripts/research.py wait rsch_... [--out report.md]

Reads API_URL and ACCESS_TOKEN from the environment or from a .env file next to
this recipe's README.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RECIPE_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = RECIPE_ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def call(method: str, path: str, body: dict | None = None) -> dict:
    url = os.environ["API_URL"].rstrip("/") + path
    request = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"authorization": f"Bearer {os.environ['ACCESS_TOKEN']}", "content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        sys.exit(f"{method} {path} -> HTTP {exc.code}: {exc.read().decode()}")


def download(url: str) -> str:
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        sys.exit(
            f"Downloading the report failed: HTTP {exc.code}: {exc.read().decode(errors='replace')[:500]}"
        )


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="start a research job")
    start.add_argument("topic")
    start.add_argument("--processor", help="e.g. lite for a cheap smoke test, ultra for depth")
    status = sub.add_parser("status", help="show a job's status")
    status.add_argument("research_id")
    wait = sub.add_parser("wait", help="poll until the job finishes, then save the report")
    wait.add_argument("research_id")
    wait.add_argument("--out", default="report.md")
    wait.add_argument("--every", type=int, default=20, help="seconds between checks")
    args = parser.parse_args(argv)

    if args.command == "start":
        body = {"topic": args.topic}
        if args.processor:
            body["processor"] = args.processor
        print(json.dumps(call("POST", "/research", body), indent=2))
    elif args.command == "status":
        print(json.dumps(call("GET", f"/research/{args.research_id}"), indent=2))
    else:
        while True:
            job = call("GET", f"/research/{args.research_id}")
            print(f"{time.strftime('%H:%M:%S')}  {job['status']}", flush=True)
            if job["status"] == "completed":
                Path(args.out).write_text(download(job["report_url"]), encoding="utf-8")
                print(f"Saved {args.out}")
                return
            if job["status"] == "failed":
                sys.exit(f"Research failed: {job.get('error')}")
            time.sleep(args.every)


if __name__ == "__main__":
    main()
