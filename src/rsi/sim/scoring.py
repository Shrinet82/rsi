"""Shared scoring: one place that turns a classification and a truth into a score row."""
from __future__ import annotations

import concurrent.futures as cf
from pathlib import Path
from typing import Callable, Iterator

from rsi import kill
from rsi.config import REPO_ROOT
from rsi.interfaces import Classification, Classifier, ClassifyContext, ScoreRow, ScoringAborted, Truth


def score_item(
    truth: Truth,
    cl: Classification,
    kind: str,
    set_name: str,
    prompt_ref: str | None,
    message_id: str,
    policy_version: int,
    sim_time: str,
    run_id: str | None = None,
    pred_owner: str | None = None,
) -> ScoreRow:
    row = ScoreRow(
        kind=kind, set_name=set_name, prompt_ref=prompt_ref or cl.prompt_ref, message_id=message_id, policy_version=policy_version,
        is_chatter=int(truth.is_chatter), sim_time=sim_time, run_id=run_id, needs_human=int(cl.needs_human),
        truth_area=truth.area, truth_priority=truth.priority, truth_owner=truth.owner,
        pred_is_ticket=None if cl.is_ticket is None else int(cl.is_ticket),
        pred_area=cl.area, pred_priority=cl.priority, pred_owner=pred_owner,
    )
    if truth.is_chatter:
        row.false_positive = int(bool(cl.is_ticket) and not cl.needs_human)
        return row
    usable = bool(cl.is_ticket) and not cl.needs_human
    row.area_ok = int(usable and cl.area == truth.area)
    row.priority_ok = int(usable and cl.priority == truth.priority)
    row.joint_ok = int(bool(row.area_ok and row.priority_ok))
    if pred_owner is not None or truth.owner is not None:
        row.owner_ok = int(usable and pred_owner == truth.owner)
    return row


def score_set(
    classifier: Classifier,
    items: list[dict],
    kind: str,
    set_name: str,
    prompt_ref: str | None,
    run_id: str | None,
    context: ClassifyContext,
    truth_fn: Callable[[dict], Truth],
    workers: int,
    batch_size: int,
    abort_fraction: float,
    kill_root: Path = REPO_ROOT,
) -> Iterator[list[ScoreRow]]:
    """Yield one list of rows per batch. Errored items are counted wrong; too many errors raise ScoringAborted."""
    errors = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for lo in range(0, len(items), batch_size):
            if kind.startswith("gate"):
                kill.check(kill_root)
            batch = items[lo : lo + batch_size]
            results = list(ex.map(lambda it: classifier.classify(it["text"], context), batch))
            rows = []
            for it, cl in zip(batch, results):
                errors += int(cl.errored)
                rows.append(score_item(truth_fn(it), cl, kind, set_name, prompt_ref, it["message_id"],
                                       context.policy_version, context.sim_time, run_id))
            if errors / len(items) > abort_fraction:
                raise ScoringAborted(set_name, errors / len(items))
            yield rows
    if errors / max(len(items), 1) > abort_fraction:
        raise ScoringAborted(set_name, errors / len(items))
