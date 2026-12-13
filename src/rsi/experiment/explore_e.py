"""Exploratory comparison (implementation_plan.md section 10): arm E against the stored headline arms A to D.

Same post-drift audit items, the same paired bootstrap and parameters as the headline verdict, but no pass or fail:
E is not part of the pre-registered test. Reads only stored rows.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from rsi.config import REPO_ROOT, Config, load_config
from rsi.experiment.headline import _load_arm
from rsi.experiment.report import episode_summary
from rsi.experiment.stats import paired_bootstrap

OTHERS = ("A", "B", "C", "D")


def compare(explore_dir: Path, headline_dir: Path, cfg: Config) -> dict:
    per_seed: list[dict] = []
    groups: dict[str, list[list[float]]] = {x: [] for x in OTHERS}
    incomplete: list[dict] = []
    for seed in range(1, cfg.seeds_primary + 1):
        e, why = _load_arm(explore_dir / f"E_{seed}" / "rsi.db", cfg.audit_size)
        if e is None:
            incomplete.append({"seed": seed, "reason": why})
            continue
        row: dict = {"seed": seed, "E": 100.0 * sum(e.values()) / len(e)}
        others: dict[str, dict[str, int]] = {}
        for x in OTHERS:
            o, why = _load_arm(headline_dir / f"{x}_{seed}" / "rsi.db", cfg.audit_size)
            if o is None or set(o) != set(e):
                incomplete.append({"seed": seed, "reason": why or f"{x} scored different audit items"})
                break
            others[x] = o
        else:
            for x in OTHERS:
                row[x] = 100.0 * sum(others[x].values()) / len(others[x])
                row[f"E-{x}"] = row["E"] - row[x]
                groups[x].append([float(e[m] - others[x][m]) for m in sorted(e)])
            per_seed.append(row)
    out: dict = {"n": len(per_seed), "incomplete": incomplete, "per_seed": per_seed, "vs": {}}
    for x in OTHERS:
        if not groups[x]:
            continue
        b = paired_bootstrap(groups[x], cfg.bootstrap_resamples, cfg.bootstrap_seed)
        out["vs"][x] = {"mean_points": 100 * b.mean, "p_better": b.p, "ci": [100 * b.low, 100 * b.high],
                        "seeds_better": sum(1 for r in per_seed if r[f"E-{x}"] > 0),
                        "seeds_worse": sum(1 for r in per_seed if r[f"E-{x}"] < 0)}
    return out


def promotions(explore_dir: Path) -> list[dict]:
    """Every attempt of every E episode: outcome, gate numbers and, for a promotion, the settings before and after."""
    rows: list[dict] = []
    for root in sorted(explore_dir.glob("E_*")):
        c = sqlite3.connect(root / "rsi.db")
        c.row_factory = sqlite3.Row
        try:
            for p in c.execute("SELECT * FROM promotions ORDER BY sim_time, promotion_id"):
                r = {"episode": root.name, "run_id": p["run_id"], "status": p["status"], "sim_time": p["sim_time"],
                     "gain": p["gate_b_gain"], "p": p["gate_b_p"], "reason": p["reason"]}
                if p["status"] == "promoted":
                    bundles = root / "prompts" / "bundles"
                    r["from"] = json.loads((bundles / p["from_bundle"] / "retrieval.json").read_text())
                    r["to"] = json.loads((bundles / p["to_bundle"] / "retrieval.json").read_text())
                rows.append(r)
        finally:
            c.close()
    return rows


def summaries(explore_dir: Path, cfg: Config) -> list[dict]:
    out = []
    for root in sorted(explore_dir.glob("E_*")):
        c = sqlite3.connect(root / "rsi.db")
        c.row_factory = sqlite3.Row
        try:
            out.append(episode_summary(c, cfg))
        finally:
            c.close()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rsi.experiment.explore_e")
    ap.add_argument("--experiment-id", default="explore-e")
    ap.add_argument("--headline-id", default="headline")
    ap.add_argument("--root", default=str(REPO_ROOT))
    a = ap.parse_args(argv)
    cfg = load_config(Path(a.root))
    runs = Path(a.root) / "runs"
    result = compare(runs / a.experiment_id, runs / a.headline_id, cfg)
    result["promotions"] = promotions(runs / a.experiment_id)
    result["episodes"] = summaries(runs / a.experiment_id, cfg)
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
