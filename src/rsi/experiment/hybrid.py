"""Stage 6 verdict (implementation_plan.md section 11): the headline Pass Rule with arm H against arm B, plus the
learning curve, the learner's share of answers and the threshold history. Reads only stored rows."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

from rsi.config import REPO_ROOT, Config, load_config
from rsi.experiment.headline import _load_arm, seeds_needed
from rsi.experiment.stats import paired_bootstrap
from rsi.interfaces import parse_time

WINDOW_WEEKS = 5


def verdict(runs: Path, cfg: Config) -> dict:
    groups: list[list[float]] = []
    per_seed: list[dict] = []
    incomplete: list[dict] = []
    for seed in range(1, cfg.seeds_primary + 1):
        h, why_h = _load_arm(runs / f"H_{seed}" / "rsi.db", cfg.audit_size)
        b, why_b = _load_arm(runs / f"B_{seed}" / "rsi.db", cfg.audit_size)
        if h is None or b is None or set(h) != set(b):
            incomplete.append({"seed": seed, "reason": why_h or why_b or "H and B scored different audit items"})
            continue
        ids = sorted(h)
        groups.append([float(h[m] - b[m]) for m in ids])
        per_seed.append({"seed": seed, "H": 100 * sum(h.values()) / len(h), "B": 100 * sum(b.values()) / len(b)})
    n = len(per_seed)
    out: dict = {"n": n, "incomplete": incomplete, "per_seed": per_seed}
    if n < cfg.min_seeds:
        out["verdict"] = "not_testable"
        return out
    boot = paired_bootstrap(groups, cfg.bootstrap_resamples, cfg.bootstrap_seed)
    mean = sum(r["H"] - r["B"] for r in per_seed) / n
    better = sum(1 for r in per_seed if r["H"] > r["B"])
    need = seeds_needed(n, cfg.pass_seed_fraction)
    cond = {"mean_gain": mean >= cfg.pass_mean_gain, "significant": boot.p < cfg.pass_alpha, "seed_fraction": better >= need}
    out.update(verdict="pass" if all(cond.values()) else "fail", mean_gain_vs_b=mean, p_vs_b=boot.p,
               ci_vs_b=[100 * boot.low, 100 * boot.high], seeds_better=better, seeds_needed=need, conditions=cond)
    return out


def learning_curve(runs: Path, cfg: Config, arms: tuple[str, ...] = ("B", "D", "H")) -> dict[str, list[float | None]]:
    """Mean over complete seeds of stream joint accuracy (tickets only) per window of WINDOW_WEEKS simulated weeks."""
    start = parse_time(cfg.week1_start)
    n_win = -(-cfg.weeks // WINDOW_WEEKS)
    out: dict[str, list[float | None]] = {}
    for arm in arms:
        sums, counts = [0.0] * n_win, [0] * n_win
        for db in sorted(runs.glob(f"{arm}_*/rsi.db")):
            c = sqlite3.connect(db)
            try:
                for t, ok in c.execute("SELECT sim_time, joint_ok FROM scores WHERE kind='stream' AND is_chatter=0"):
                    w = min(n_win - 1, (parse_time(t) - start) // timedelta(weeks=WINDOW_WEEKS))
                    sums[w] += ok or 0
                    counts[w] += 1
            finally:
                c.close()
        out[arm] = [100 * s / k if k else None for s, k in zip(sums, counts)]
    return out


def learner_share(runs: Path) -> dict[str, dict[str, float]]:
    """Per H episode: the share of ticket decisions whose area or priority came from the learner."""
    out = {}
    for db in sorted(runs.glob("H_*/rsi.db")):
        c = sqlite3.connect(db)
        try:
            rows = [r[0] or "" for r in c.execute("SELECT prompt_hash FROM decisions WHERE is_ticket=1")]
        finally:
            c.close()
        n = max(len(rows), 1)
        out[db.parent.name] = {"area": sum(h.endswith(("|L10", "|L11")) for h in rows) / n,
                               "priority": sum(h.endswith(("|L01", "|L11")) for h in rows) / n}
    return out


def thresholds(runs: Path) -> list[dict]:
    rows = []
    for db in sorted(runs.glob("H_*/rsi.db")):
        c = sqlite3.connect(db)
        c.row_factory = sqlite3.Row
        try:
            for p in c.execute("SELECT * FROM promotions ORDER BY sim_time, promotion_id"):
                ga = json.loads(p["gate_a_scores"]) if p["gate_a_scores"] else {}
                rows.append({"episode": db.parent.name, "sim_time": p["sim_time"], "status": p["status"], "reason": p["reason"],
                             "labels": ga.get("labels"), "best": ga.get("best"), "rank_gain": None if "best_accuracy" not in ga
                             else 100 * (ga["best_accuracy"] - ga["incumbent_accuracy"]), "judge_gain": p["gate_b_gain"], "p": p["gate_b_p"]})
        finally:
            c.close()
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rsi.experiment.hybrid")
    ap.add_argument("--experiment-id", default="hybrid")
    ap.add_argument("--root", default=str(REPO_ROOT))
    a = ap.parse_args(argv)
    cfg = load_config(Path(a.root), profile="long")
    runs = Path(a.root) / "runs" / a.experiment_id
    print(json.dumps({"verdict": verdict(runs, cfg), "learning_curve": learning_curve(runs, cfg),
                      "learner_share": learner_share(runs), "attempts": thresholds(runs)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
