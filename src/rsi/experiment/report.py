"""Plain-text report of an experiment directory. Reads only stored rows: scores, episodes, labels, promotions."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

from rsi.config import REPO_ROOT, Config, load_config
from rsi.experiment import metrics as m
from rsi.interfaces import fmt_time, parse_time
from rsi.promoter.checks import sentences
from rsi.triage.prompt import editable_region


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}"


def episode_summary(conn: sqlite3.Connection, cfg: Config) -> dict:
    ep = conn.execute("SELECT * FROM episodes").fetchone()
    drift = fmt_time(parse_time(cfg.week1_start) + timedelta(days=7 * (cfg.drift_week - 1)))
    stream = m.fetch(conn, "stream")
    pre = [r for r in stream if r["sim_time"] < drift]
    post = [r for r in stream if r["sim_time"] >= drift]
    rec = m.recovery(stream, drift, cfg.week1_start, cfg.pre_level_weeks, cfg.recovery_window, cfg.recovery_tolerance)
    promos = dict(conn.execute("SELECT status, COUNT(*) FROM promotions GROUP BY status").fetchall())
    return {
        "arm": ep["arm"], "seed": ep["seed"], "status": ep["status"], "requests": ep["requests_issued"], "calls": ep["calls_made"],
        "stream_joint": m.joint_accuracy(stream), "pre_joint": m.joint_accuracy(pre), "post_joint": m.joint_accuracy(post),
        "area": m.area_accuracy(stream), "priority": m.priority_accuracy(stream), "owner": m.owner_accuracy(stream),
        "chatter_fp": None if ep["arm"] == "D" else m.false_positive_rate(stream),
        "audit_pre": m.joint_accuracy(m.fetch(conn, "audit", "audit_pre")),
        "audit_post": m.joint_accuracy(m.fetch(conn, "audit", "audit_post")),
        "labels": conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0], "promotions": promos,
        "recovery_tickets": rec.tickets_to_recover, "recovery_censored_at": rec.censored_at,
    }


def changed_sentences(parent_prompt: str, child_prompt: str) -> tuple[list[str], list[str]]:
    """(added, removed) sentences of the editable region, so a human can read exactly what a promotion changed."""
    old, new = sentences(editable_region(parent_prompt)), sentences(editable_region(child_prompt))
    return [s for s in new if s not in old], [s for s in old if s not in new]


def promotions_section(experiment_dir: Path) -> str:
    """One block per promoted bundle of every arm C episode: the gate numbers and the changed sentences."""
    out: list[str] = []
    for root in sorted(experiment_dir.glob("C_*")):
        bundles = root / "prompts" / "bundles"
        for meta_file in sorted(bundles.glob("*/meta.json")):
            meta = json.loads(meta_file.read_text())
            if not meta.get("parent"):
                continue
            added, removed = changed_sentences((bundles / meta["parent"] / "prompt.md").read_text(), (meta_file.parent / "prompt.md").read_text())
            gb = meta.get("gate_b", {})
            out.append(f"### {root.name} bundle {meta['bundle_id']} (from {meta['parent']}, candidate {meta['candidate_id']}, {meta.get('variant')})")
            out.append(f"gate B: {gb.get('incumbent')} -> {gb.get('candidate')}, gain {gb.get('gain')} points, p {gb.get('p')}")
            out += [f"+ {s}" for s in added] + [f"- {s}" for s in removed]
    return "\n".join(out)


def render(experiment_dir: Path, cfg: Config) -> str:
    rows = []
    for db in sorted(experiment_dir.glob("*_*/rsi.db")):
        c = sqlite3.connect(db)
        c.row_factory = sqlite3.Row
        rows.append(episode_summary(c, cfg))
        c.close()
    head = "| arm | seed | status | stream | pre-drift | post-drift | area | priority | owner | chatter FP | audit pre | audit post | labels | promos | requests | calls | recovery |"
    lines = [head, "|" + " --- |" * 17]
    for r in sorted(rows, key=lambda r: (r["seed"], r["arm"])):
        rec = f"{r['recovery_tickets']}" if r["recovery_tickets"] is not None else f">{r['recovery_censored_at']}"
        lines.append(
            f"| {r['arm']} | {r['seed']} | {r['status']} | {_pct(r['stream_joint'])} | {_pct(r['pre_joint'])} | {_pct(r['post_joint'])} | "
            f"{_pct(r['area'])} | {_pct(r['priority'])} | {_pct(r['owner'])} | {_pct(r['chatter_fp'])} | {_pct(r['audit_pre'])} | "
            f"{_pct(r['audit_post'])} | {r['labels']} | {sum(r['promotions'].values())} | {r['requests']} | {r['calls']} | {rec} |")
    promos = promotions_section(experiment_dir)
    return "\n".join(lines) + (f"\n\n## Promotions\n\n{promos}" if promos else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rsi.experiment.report")
    ap.add_argument("--experiment-id", required=True)
    ap.add_argument("--root", default=str(REPO_ROOT))
    ap.add_argument("--profile")
    ap.add_argument("--weeks", type=int)
    ap.add_argument("--drift-week", type=int)
    ap.add_argument("--set", action="append", default=[], dest="overrides")
    a = ap.parse_args(argv)
    cfg = load_config(profile=a.profile, weeks=a.weeks, drift_week=a.drift_week, overrides=a.overrides)
    print(render(Path(a.root) / "runs" / a.experiment_id, cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
