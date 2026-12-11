"""Stage 0 spike (Q6): how well does the frozen baseline prompt do on 150 policy-version-1 tickets?"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import json
import random

import jsonschema

from common import CLASSIFIER, ROOT, client, converse, cost, load_jsonl, load_yaml, parse, policy_truth, render, schema_for

TEMPLATE = (ROOT / "prompts/baseline.md").read_text()
TEAM = load_yaml("team_v1.yaml")
SCHEMA = schema_for(TEAM)
RT = client()


def one(rec):
    system, user = render(TEMPLATE, TEAM, rec["text"])
    out, tin, tout, sec = converse(RT, CLASSIFIER, system, user)
    obj = parse(out)
    valid = False
    if obj is not None:
        try:
            jsonschema.validate(obj, SCHEMA)
            valid = True
        except jsonschema.ValidationError:
            pass
    return obj, valid, tin, tout


def main() -> None:
    truth = policy_truth(load_yaml("policy_v1.yaml"))
    tickets = [t for t in load_jsonl(ROOT / "data/tickets.jsonl") if truth(t["component"], t["severity"])]
    rng = random.Random(2)
    sample = rng.sample(tickets, 150)
    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, sample))
    n = len(sample)
    area_ok = prio_ok = joint = invalid = 0
    tin = tout = 0
    confusions = collections.Counter()
    for rec, (obj, valid, a, b) in zip(sample, res):
        tin += a
        tout += b
        ta, tp = truth(rec["component"], rec["severity"])
        if not valid:
            invalid += 1
            continue
        ok_a, ok_p = obj["area"] == ta, obj["priority"] == tp
        area_ok += ok_a
        prio_ok += ok_p
        joint += ok_a and ok_p
        if not ok_a:
            confusions[(ta, obj["area"])] += 1
    report = {
        "n": n,
        "invalid": invalid,
        "joint_acc": joint / n,
        "area_acc": area_ok / n,
        "priority_acc": prio_ok / n,
        "tokens_in": tin,
        "tokens_out": tout,
        "cost_usd": cost(CLASSIFIER, tin, tout),
        "top_area_confusions": [[list(k), v] for k, v in confusions.most_common(8)],
    }
    (ROOT / "data/raw/baseline_probe.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
