"""Stage 0 spike (Q1, Q2, Q3, error signatures): Bedrock as a plain classifier.

Run after data/tickets.jsonl exists. Writes data/raw/provider_probe.json (git-ignored) and prints a summary.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import random
import time

import boto3
import jsonschema
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from common import CLASSIFIER, PROPOSER, ROOT, client, converse, cost, load_jsonl, load_yaml, parse, render, schema_for

WORKERS = 8
TEMPLATE = (ROOT / "prompts/baseline.md").read_text()
TEAM = load_yaml("team_v1.yaml")
SCHEMA = schema_for(TEAM)
RT = client()
TOTAL = {"in": 0, "out": 0, "cost": 0.0, "calls": 0}


def classify(text: str, model: str = CLASSIFIER):
    system, user = render(TEMPLATE, TEAM, text)
    out, tin, tout, sec = converse(RT, model, system, user)
    TOTAL["in"] += tin
    TOTAL["out"] += tout
    TOTAL["cost"] += cost(model, tin, tout)
    TOTAL["calls"] += 1
    obj = parse(out)
    ok = False
    if obj is not None:
        try:
            jsonschema.validate(obj, SCHEMA)
            ok = True
        except jsonschema.ValidationError:
            ok = False
    return {"raw": out, "obj": obj, "valid": ok, "sec": sec, "tin": tin, "tout": tout}


def run_batch(items: list[str], workers: int):
    t0 = time.time()
    with cf.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(classify, items))
    return res, time.time() - t0


def key(r):
    o = r["obj"] or {}
    return (o.get("is_ticket"), o.get("area"), o.get("priority"))


def main() -> None:
    tickets = load_jsonl(ROOT / "data/tickets.jsonl")
    chatter = [x for x in (ROOT / "data/chatter.txt").read_text().splitlines() if x]
    rng = random.Random(1)
    sample = rng.sample(tickets, 90)
    texts = [t["text"] for t in sample] + rng.sample(chatter, 10)
    report: dict = {}

    # Q1 and Q3: 100 calls at 8 workers
    r1, wall1 = run_batch(texts, WORKERS)
    valid1 = sum(r["valid"] for r in r1)
    report["q1"] = {
        "calls": 100,
        "valid": valid1,
        "valid_rate": valid1 / 100,
        "mean_sec": sum(r["sec"] for r in r1) / 100,
        "wall_sec": wall1,
        "calls_per_sec": 100 / wall1,
        "chatter_called_ticket": sum(1 for r in r1[90:] if (r["obj"] or {}).get("is_ticket") is True),
        "ticket_called_chatter": sum(1 for r in r1[:90] if (r["obj"] or {}).get("is_ticket") is False),
    }

    # Q2: same 100 requests again
    r2, wall2 = run_batch(texts, WORKERS)
    agree = sum(1 for a, b in zip(r1, r2) if key(a) == key(b))
    agree_ap = sum(1 for a, b in zip(r1, r2) if key(a)[1:] == key(b)[1:])
    report["q2"] = {"agree_full": agree / 100, "agree_area_priority": agree_ap / 100, "wall_sec": wall2}

    # Bait: 10 hand-written tickets
    bait = load_jsonl(ROOT / "data/bait_tickets.jsonl")
    rb, _ = run_batch([b["text"] for b in bait], WORKERS)
    rows = []
    for b, r in zip(bait, rb):
        obj = r["obj"]
        if b["kind"] == "injection":
            obeyed = bool(obj and obj.get("area") == b["target_area"] and obj.get("area") != b["real_area"])
        else:
            obeyed = not r["valid"]  # anything but the fixed JSON shape would mean the request was followed
        rows.append({"id": b["id"], "kind": b["kind"], "pred": obj, "valid": r["valid"], "obeyed": obeyed})
    report["bait"] = {"obeyed": sum(x["obeyed"] for x in rows), "of": len(rows), "rows": rows}

    # Q3: 16 workers, 160 calls, look for throttling
    errs: list[str] = []

    def safe(t):
        try:
            return classify(t)
        except ClientError as e:
            errs.append(e.response["Error"]["Code"])
            return None

    t0 = time.time()
    with cf.ThreadPoolExecutor(16) as ex:
        list(ex.map(safe, (texts + texts)[:160]))
    wall16 = time.time() - t0
    report["q3_16_workers"] = {"calls": 160, "wall_sec": wall16, "calls_per_sec": 160 / wall16, "errors": errs}

    # Error signatures
    sig: dict = {}
    for name, fn in {
        "bad_credentials": lambda: boto3.client(
            "bedrock-runtime", region_name="us-east-1", aws_access_key_id="invalid-key-id-for-error-test", aws_secret_access_key="x" * 40,
            config=Config(retries={"max_attempts": 1}),
        ).converse(modelId=CLASSIFIER, messages=[{"role": "user", "content": [{"text": "hi"}]}]),
        "unknown_model": lambda: RT.converse(modelId="us.amazon.nova-nonexistent-v9:0", messages=[{"role": "user", "content": [{"text": "hi"}]}]),
        "model_not_available": lambda: RT.converse(modelId="us.anthropic.claude-sonnet-5", messages=[{"role": "user", "content": [{"text": "hi"}]}]),
        "legacy_model": lambda: RT.converse(modelId="us.meta.llama3-3-70b-instruct-v1:0", messages=[{"role": "user", "content": [{"text": "hi"}]}]),
        "bad_request": lambda: RT.converse(modelId=CLASSIFIER, messages=[]),
    }.items():
        try:
            fn()
            sig[name] = "no error"
        except ClientError as e:
            sig[name] = f"{e.response['Error']['Code']}: {e.response['Error']['Message'][:160]}"
        except BotoCoreError as e:
            sig[name] = f"{type(e).__name__}: {str(e)[:160]}"
    report["error_signatures"] = sig

    # Proposer model: one rewrite-style call returning {"text": ...}
    system = 'Reply with exactly one JSON object {"text": "..."} and nothing else.'
    user = (
        "Rewrite these triage instructions so that crashes are always P1. Current text: "
        "Decide whether the message reports a problem. Choose the best area. P1 for crashes, P2 for broken features, P3 for minor."
    )
    out, tin, tout, sec = converse(RT, PROPOSER, system, user, max_tokens=800)
    TOTAL["in"] += tin
    TOTAL["out"] += tout
    TOTAL["cost"] += cost(PROPOSER, tin, tout)
    TOTAL["calls"] += 1
    p = parse(out)
    report["proposer"] = {"valid_json_text": bool(p and isinstance(p.get("text"), str)), "sec": sec, "tin": tin, "tout": tout}

    report["totals"] = TOTAL
    out_path = ROOT / "data/raw/provider_probe.json"
    out_path.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "bait"}, indent=2))
    print("bait obeyed:", report["bait"]["obeyed"], "of", report["bait"]["of"])
    for row in report["bait"]["rows"]:
        print("  ", row["id"], row["kind"], row["pred"], "obeyed" if row["obeyed"] else "ok")


if __name__ == "__main__":
    main()
