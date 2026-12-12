"""The Pass Rule (design.md): the single success definition, computed once from stored audit scores."""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np

from rsi.config import REPO_ROOT, Config, load_config
from rsi.experiment.stats import paired_bootstrap

AUDIT_SET = "audit_post"
ARMS = ("A", "B", "C")


@dataclass
class SeedData:
    seed: int
    complete: bool
    reason: str = ""
    joint: dict[str, dict[str, int]] = field(default_factory=dict)  # arm -> message id -> joint_ok


@dataclass
class Verdict:
    verdict: str  # pass, fail or not_testable
    n: int
    incomplete: list[dict]
    mean_gain_vs_a: float | None = None  # points
    mean_gain_vs_b: float | None = None
    p_vs_a: float | None = None
    p_vs_b: float | None = None
    ci_vs_a: tuple[float, float] | None = None  # 95% interval, points, conditional on these seeds
    ci_vs_b: tuple[float, float] | None = None
    seeds_better: int = 0
    seeds_needed: int = 0
    conditions: dict[str, bool] = field(default_factory=dict)


def seeds_needed(n: int, fraction: float) -> int:
    """ceil(fraction * n) in exact arithmetic (4 for n = 4 and n = 5 at 0.8)."""
    return math.ceil(Fraction(str(fraction)) * n)


def _load_arm(db: Path, audit_size: int) -> tuple[dict[str, int] | None, str]:
    if not db.exists():
        return None, f"missing {db.parent.name}"
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        status = c.execute("SELECT status FROM episodes").fetchone()["status"]
        done = c.execute("SELECT 1 FROM audit_log WHERE action='audit_complete' AND detail=?", (AUDIT_SET,)).fetchone()
        rows = c.execute("SELECT message_id, joint_ok FROM scores WHERE kind='audit' AND set_name=? AND is_chatter=0", (AUDIT_SET,)).fetchall()
    finally:
        c.close()
    if status != "done":
        return None, f"{db.parent.name} is {status}"
    if not done or len(rows) != audit_size:
        return None, f"{db.parent.name} has no complete post-drift audit read"
    return {r["message_id"]: r["joint_ok"] or 0 for r in rows}, ""


def load_seed(experiment_dir: Path, seed: int, audit_size: int) -> SeedData:
    joint: dict[str, dict[str, int]] = {}
    for arm in ARMS:
        data, why = _load_arm(experiment_dir / f"{arm}_{seed}" / "rsi.db", audit_size)
        if data is None:
            return SeedData(seed, False, why)
        joint[arm] = data
    if not (set(joint["A"]) == set(joint["B"]) == set(joint["C"])):
        return SeedData(seed, False, "the arms scored different audit items")
    return SeedData(seed, True, "", joint)


def evaluate(experiment_dir: Path, cfg: Config) -> Verdict:
    seeds = [load_seed(experiment_dir, s, cfg.audit_size) for s in range(1, cfg.seeds_primary + 1)]
    done = [s for s in seeds if s.complete]
    bad = [{"seed": s.seed, "reason": s.reason} for s in seeds if not s.complete]
    n = len(done)
    if n < cfg.min_seeds:
        return Verdict("not_testable", n, bad)
    groups: dict[str, list[list[float]]] = {"A": [], "B": []}
    gains: dict[str, list[float]] = {"A": [], "B": []}
    better = 0
    for s in done:
        acc = {a: sum(s.joint[a].values()) / len(s.joint[a]) for a in ARMS}
        for x in ("A", "B"):
            ids = sorted(s.joint["C"])
            groups[x].append([float(s.joint["C"][m] - s.joint[x][m]) for m in ids])
            gains[x].append(100.0 * (acc["C"] - acc[x]))
        better += int(acc["C"] > acc["A"] and acc["C"] > acc["B"])
    boots = {x: paired_bootstrap(groups[x], cfg.bootstrap_resamples, cfg.bootstrap_seed) for x in ("A", "B")}
    mean = {x: sum(gains[x]) / n for x in ("A", "B")}
    need = seeds_needed(n, cfg.pass_seed_fraction)
    cond = {
        "mean_gain": all(mean[x] >= cfg.pass_mean_gain for x in ("A", "B")),
        "significant": all(boots[x].p < cfg.pass_alpha for x in ("A", "B")),
        "seed_fraction": better >= need,
    }
    return Verdict("pass" if all(cond.values()) else "fail", n, bad, mean["A"], mean["B"], boots["A"].p, boots["B"].p,
                   (100 * boots["A"].low, 100 * boots["A"].high), (100 * boots["B"].low, 100 * boots["B"].high), better, need, cond)


def per_seed_differences(experiment_dir: Path, seeds: list[int], audit_size: int) -> tuple[list[float], list[float]]:
    """Per-seed (C minus A) and (C minus B) post-drift audit differences in points, for pilot seeds with complete episodes."""
    vs_a: list[float] = []
    vs_b: list[float] = []
    for s in seeds:
        d = load_seed(experiment_dir, s, audit_size)
        if not d.complete:
            continue
        acc = {a: sum(d.joint[a].values()) / len(d.joint[a]) for a in ARMS}
        vs_a.append(100.0 * (acc["C"] - acc["A"]))
        vs_b.append(100.0 * (acc["C"] - acc["B"]))
    return vs_a, vs_b


def pass_probability(diffs_vs_a: list[float], diffs_vs_b: list[float], cfg: Config, draws: int = 2000, seed: int = 7) -> float | None:
    """Simulated share of 5-seed experiments that satisfy items 1 and 3 of the Pass Rule, from pilot per-seed differences.

    Assumes independent normal seed effects with the pilot's mean and spread; item 2 (the bootstrap) is not modelled,
    so the figure is an upper bound. None when fewer than two pilot seeds exist.
    """
    if len(diffs_vs_a) < 2 or len(diffs_vs_b) < 2:
        return None
    rng = np.random.default_rng(seed)
    n = cfg.seeds_primary
    ma, sa = float(np.mean(diffs_vs_a)), float(np.std(diffs_vs_a, ddof=1))
    mb, sb = float(np.mean(diffs_vs_b)), float(np.std(diffs_vs_b, ddof=1))
    a = rng.normal(ma, sa, size=(draws, n))
    b = rng.normal(mb, sb, size=(draws, n))
    ok1 = (a.mean(axis=1) >= cfg.pass_mean_gain) & (b.mean(axis=1) >= cfg.pass_mean_gain)
    ok3 = ((a > 0) & (b > 0)).sum(axis=1) >= seeds_needed(n, cfg.pass_seed_fraction)
    return float((ok1 & ok3).mean())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rsi.experiment.headline")
    ap.add_argument("--experiment-id", default="headline")
    ap.add_argument("--root", default=str(REPO_ROOT))
    ap.add_argument("--runs-dir", help="default: <root>/runs/<experiment-id>")
    ap.add_argument("--pilot-seeds", help="comma-separated development seeds: print per-seed differences and the pass probability instead")
    a = ap.parse_args(argv)
    cfg = load_config(Path(a.root))
    runs = Path(a.runs_dir) if a.runs_dir else Path(a.root) / "runs" / a.experiment_id
    if a.pilot_seeds:
        va, vb = per_seed_differences(runs, [int(x) for x in a.pilot_seeds.split(",")], cfg.audit_size)
        print(json.dumps({"vs_a": va, "vs_b": vb, "pass_probability": pass_probability(va, vb, cfg)}, indent=2))
        return 0
    v = evaluate(runs, cfg)
    print(json.dumps(asdict(v), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
