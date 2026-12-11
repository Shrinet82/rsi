"""Build data/tickets.jsonl from data/raw/bugs.jsonl (and optionally the committed fixture)."""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rsi.sim import dataset  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "data/raw/bugs.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "data/tickets.jsonl"))
    ap.add_argument("--fixture", action="store_true", help="also write tests/fixtures/tickets_small.jsonl")
    args = ap.parse_args()

    policy = yaml.safe_load((ROOT / "data/policy_v1.yaml").read_text())
    components = {c for a in policy["areas"].values() for c in a["components"]}
    records = dataset.build(dataset.read_jsonl(Path(args.raw)), components=components)
    out = Path(args.out)
    dataset.write_jsonl(out, records)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"wrote {len(records)} records to {out}\nsha256 {digest}")
    counts: dict[str, int] = {}
    for r in records:
        counts[r["component"]] = counts.get(r["component"], 0) + 1
    for comp, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {comp}: {n}")
    if args.fixture:
        fx = dataset.fixture(records)
        dataset.write_jsonl(ROOT / "tests/fixtures/tickets_small.jsonl", fx)
        print(f"fixture: {len(fx)} records")


if __name__ == "__main__":
    main()
