"""The promotion gate: rank candidates on gate set A, confirm the winner on a fresh gate set B."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from rsi.config import REPO_ROOT, Config
from rsi.db import Tx, insert_scores
from rsi.experiment.metrics import joint_accuracy
from rsi.experiment.stats import paired_bootstrap
from rsi.interfaces import Classifier, ClassifyContext, PromptSpec, Truth
from rsi.sim.scoring import score_set


@dataclass
class GateOutcome:
    winner: str | None = None  # candidate id
    gate_a: dict[str, float] = field(default_factory=dict)  # prompt_ref -> joint accuracy on gate set A
    n_a: int = 0
    n_b: int = 0
    incumbent_b: float | None = None
    winner_b: float | None = None
    gain_points: float | None = None
    p: float | None = None
    passed: bool = False
    reason: str = ""


def pick_winner(incumbent_acc: float, cand_accs: dict[str, float]) -> str | None:
    """Largest gain over the incumbent; ties go to the lower candidate id. Gate A makes no pass or fail decision."""
    if not cand_accs:
        return None
    return sorted(cand_accs, key=lambda c: (-(cand_accs[c] - incumbent_acc), c))[0]


def confirm(diffs: list[float], cfg: Config) -> tuple[bool, float, float]:
    """Gain in points and one-sided paired-bootstrap p; pass needs both the minimum gain and p below alpha."""
    r = paired_bootstrap([diffs], cfg.gate_resamples, cfg.gate_bootstrap_seed)
    gain = 100.0 * r.mean
    return (gain >= cfg.gate_min_gain and r.p < cfg.gate_alpha), gain, r.p


def stored_rows(conn: sqlite3.Connection, kind: str, set_name: str, prompt_ref: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM scores WHERE kind=? AND set_name=? AND prompt_ref=? ORDER BY message_id",
                        (kind, set_name, prompt_ref)).fetchall()


def score_missing(
    conn: sqlite3.Connection,
    classifier: Classifier,
    items: list[dict],
    kind: str,
    set_name: str,
    prompt_ref: str,
    run_id: str,
    ctx: ClassifyContext,
    truth_fn: Callable[[dict], Truth],
    cfg: Config,
    workers: int,
    kill_root: Path = REPO_ROOT,
) -> list[sqlite3.Row]:
    """Score the items that have no stored row for this prompt (so a resumed attempt costs nothing), then return all rows."""
    have = {r["message_id"] for r in stored_rows(conn, kind, set_name, prompt_ref)}
    todo = [it for it in items if it["message_id"] not in have]
    if todo:
        for rows in score_set(classifier, todo, kind, set_name, prompt_ref, run_id, ctx, truth_fn, workers,
                              cfg.gate_batch_size, cfg.error_abort_fraction, kill_root):
            with Tx(conn):
                insert_scores(conn, rows)
    return stored_rows(conn, kind, set_name, prompt_ref)


def run_gate(
    conn: sqlite3.Connection,
    cfg: Config,
    make_classifier: Callable[[PromptSpec], Classifier],
    incumbent: PromptSpec,
    candidates: dict[str, str],
    run_id: str,
    items_a: list[dict],
    items_b: list[dict],
    set_a: str,
    set_b: str,
    ctx_for: Callable[[], ClassifyContext],
    truth_fn: Callable[[dict], Truth],
    workers: int,
    kill_root: Path = REPO_ROOT,
) -> GateOutcome:
    """Rank on A (the incumbent's stored rows are reused), confirm the single winner on a fresh B."""
    out = GateOutcome(n_a=len(items_a), n_b=len(items_b))
    inc_rows = score_missing(conn, make_classifier(incumbent), items_a, "gate_a", set_a, incumbent.prompt_ref, run_id,
                             ctx_for(), truth_fn, cfg, workers, kill_root)
    inc_acc = joint_accuracy(inc_rows) or 0.0
    out.gate_a[incumbent.prompt_ref] = inc_acc
    accs: dict[str, float] = {}
    for cid in sorted(candidates):
        ref = f"{run_id}:{cid}"
        rows = score_missing(conn, make_classifier(PromptSpec(ref, candidates[cid])), items_a, "gate_a", set_a, ref, run_id,
                             ctx_for(), truth_fn, cfg, workers, kill_root)
        accs[cid] = joint_accuracy(rows) or 0.0
        out.gate_a[ref] = accs[cid]
    out.winner = pick_winner(inc_acc, accs)
    if out.winner is None:
        out.reason = "no_candidate"
        return out
    ref = f"{run_id}:{out.winner}"
    w_rows = score_missing(conn, make_classifier(PromptSpec(ref, candidates[out.winner])), items_b, "gate_b", set_b, ref,
                           run_id, ctx_for(), truth_fn, cfg, workers, kill_root)
    i_rows = score_missing(conn, make_classifier(incumbent), items_b, "gate_b", set_b, incumbent.prompt_ref, run_id,
                           ctx_for(), truth_fn, cfg, workers, kill_root)
    w = {r["message_id"]: r["joint_ok"] or 0 for r in w_rows}
    i = {r["message_id"]: r["joint_ok"] or 0 for r in i_rows}
    diffs = [float(w[m] - i[m]) for m in sorted(w) if m in i]
    out.incumbent_b, out.winner_b = joint_accuracy(i_rows), joint_accuracy(w_rows)
    out.passed, out.gain_points, out.p = confirm(diffs, cfg)
    out.reason = "passed" if out.passed else ("gain_below_minimum" if out.gain_points < cfg.gate_min_gain else "not_significant")
    return out
