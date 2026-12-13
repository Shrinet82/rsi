"""Stage 0 spike (Q4): fetch Firefox bugs per component from the public Bugzilla REST API.

Output: data/raw/bugs.jsonl, one record per bug:
  {"id", "summary", "component", "severity", "created", "comment0"}
The first comment comes from the `description` pseudo-field, so no per-bug request is needed.
Polite: one request per second, retry on 429 and 5xx, at most `LIMIT` bugs per component.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[2]
API = "https://bugzilla.mozilla.org/rest/bug"
PAGE = 500
LIMIT = 800
FIELDS = "id,summary,component,severity,creation_time,description"
HEADERS = {"User-Agent": "rsi-research-spike/0.1 (public read-only, 1 req/s)"}


def get(params: dict) -> list[dict]:
    for attempt in range(5):
        r = requests.get(API, params=params, headers=HEADERS, timeout=90)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()["bugs"]
    raise RuntimeError(f"giving up on {params}")


def main() -> None:
    policy = yaml.safe_load((ROOT / "data/policy_v1.yaml").read_text())
    components = [c for a in policy["areas"].values() for c in a["components"]]
    out = ROOT / "data/raw/bugs.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with out.open("w") as f:
        for comp in components:
            n = 0
            offset = 0
            while n < LIMIT:
                bugs = get(
                    {
                        "product": "Firefox",
                        "component": comp,
                        "resolution": "FIXED",
                        "include_fields": FIELDS,
                        "limit": PAGE,
                        "offset": offset,
                        "order": "bug_id DESC",
                    }
                )
                time.sleep(1.0)
                for b in bugs:
                    f.write(
                        json.dumps(
                            {
                                "id": b["id"],
                                "summary": b.get("summary", ""),
                                "component": b["component"],
                                "severity": b.get("severity", ""),
                                "created": b.get("creation_time", ""),
                                "comment0": b.get("description", "") or "",
                            }
                        )
                        + "\n"
                    )
                n += len(bugs)
                offset += PAGE
                if len(bugs) < PAGE:
                    break
            counts[comp] = n
            print(f"{comp}: {n}", flush=True)
    print("total", sum(counts.values()))


if __name__ == "__main__":
    sys.exit(main())
