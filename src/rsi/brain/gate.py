"""The product's gate (product_design.md section 7). A pure function of its inputs, so it can run in a worker process.

Eligible rows are reviewed tickets whose 14-day edit window has closed and whose suggestion had an LLM answer.
An attempt runs only when the fresh (never judged) rows reach max(min_fresh, already judged), so each judge set is at
least as large as all earlier ones together. The rank set is the judged rows (plus a seeded 40% of the fresh rows while
fewer than min_rank exist); the judge set is the rest of the fresh rows. Rank predictions are cross-fitted on rank rows
only and judge predictions come from a learner fit on the rank set, so the candidate never depends on judge rows.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta
from typing import Any

from rsi.arms import hybrid as hy
from rsi.experiment.stats import paired_bootstrap

WINDOW = timedelta(days=14)
Z_ALPHA, Z_POWER = 1.645, 0.842  # one-sided alpha 0.05, power 0.8


def _parse(ts: str) -> datetime:
    return datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")


def _gate_row(r: dict, names: dict[int, str]) -> dict:
    return {"label_id": f"t{r['ticket_id']}", "text": r["text"], "final_area": names[r["area_id"]], "final_priority": r["priority"],
            "truth_area": names[r["area_id"]], "truth_priority": r["priority"], "pred_is_ticket": 1, "needs_human": 0,
            "pred_area": names.get(r["llm_area_id"]), "pred_priority": r["llm_priority"]}


def _cross_fit(rows: list[dict], min_labels: int, folds: int = 5) -> list[hy.Prediction]:
    preds: list[hy.Prediction] = [hy.NO_PREDICTION] * len(rows)
    for k in range(folds):
        learner = hy.Learner(min_labels)
        learner.fit([r for i, r in enumerate(rows) if i % folds != k])
        test = [i for i in range(len(rows)) if i % folds == k]
        for i, p in zip(test, learner.predict([rows[i]["text"] for i in test])):
            preds[i] = p
    return preds


def mde_points(discordant_fraction: float, n: int) -> float:
    """Smallest gain (points) a judge set of n paired rows detects with 80% power, given its discordance."""
    if n == 0:
        return float("inf")
    d = max(discordant_fraction, 1 / n)
    return round(100 * (Z_ALPHA + Z_POWER) * math.sqrt(d / n), 2)


def run(rows: list[dict], area_names: dict[int, str], current: dict, seed: int, now: str, *, min_fresh: int = 100,
        min_rank: int = 100, min_gain_points: float = 2.0, alpha: float = 0.05, resamples: int = 10_000,
        min_labels: int = 30) -> dict[str, Any]:
    cutoff = _parse(now) - WINDOW
    eligible = [r for r in rows if r["llm_area_id"] in area_names and r["llm_priority"] and _parse(r["first_at"]) <= cutoff]
    judged = sorted((r for r in eligible if r["judged_in"] is not None), key=lambda r: r["ticket_id"])
    fresh = sorted((r for r in eligible if r["judged_in"] is None), key=lambda r: r["ticket_id"])
    cur = hy.HybridSettings.from_dict(current)
    out: dict[str, Any] = {"current": current, "candidate": current, "rank_ids": [], "judge_ids": [], "gain_points": None,
                           "p": None, "mde_points": None, "fresh": len(fresh), "judged_total": len(judged)}
    need = max(min_fresh, len(judged))
    if len(fresh) < need:
        return {**out, "status": "not_ready", "reason": f"needs {need} fresh reviewed tickets older than 14 days, has {len(fresh)}"}

    rank, judge = list(judged), list(fresh)
    if len(rank) < min_rank:
        rng = random.Random(seed)
        moved = set(rng.sample(range(len(fresh)), int(0.4 * len(fresh))))
        rank += [r for i, r in enumerate(fresh) if i in moved]
        judge = [r for i, r in enumerate(fresh) if i not in moved]
    rank_rows = [_gate_row(r, area_names) for r in rank]
    judge_rows = [_gate_row(r, area_names) for r in judge]
    areas = list(area_names.values())

    best, _ = hy.search(rank_rows, _cross_fit(rank_rows, min_labels), areas)
    out["candidate"] = {"tau_area": best.tau_area, "tau_priority": best.tau_priority}
    out["rank_ids"] = [r["ticket_id"] for r in rank]
    if best == cur:  # nothing to test: no judge rows are used up
        return {**out, "status": "no_candidate", "reason": "the current settings are already the best on the rank set"}

    learner = hy.Learner(min_labels)
    learner.fit(rank_rows)
    jp = learner.predict([r["text"] for r in judge_rows])
    new, old = hy.joint_oks(judge_rows, jp, best, areas), hy.joint_oks(judge_rows, jp, cur, areas)
    diffs = [a - b for a, b in zip(new, old)]
    bs = paired_bootstrap([diffs], resamples, seed)
    gain = round(100 * bs.mean, 2)
    out.update({"judge_ids": [r["ticket_id"] for r in judge], "gain_points": gain, "p": round(bs.p, 4),
                "mde_points": mde_points(sum(1 for x in diffs if x) / len(diffs), len(diffs))})
    if gain >= min_gain_points and bs.p < alpha:
        return {**out, "status": "promoted", "reason": f"+{gain} points on {len(diffs)} unseen reviews, p={bs.p:.4f}"}
    return {**out, "status": "rejected", "reason": f"{gain:+} points on {len(diffs)} unseen reviews, p={bs.p:.4f} "
                                                   f"(needs +{min_gain_points} and p<{alpha})"}
