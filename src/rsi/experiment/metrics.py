"""Metrics computed from the stored `scores` rows (the only source reports and the verdict may use)."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from rsi.interfaces import fmt_time, parse_time


def fetch(conn: sqlite3.Connection, kind: str, set_name: str | None = None, prompt_ref: str | None = None) -> list[sqlite3.Row]:
    sql, args = "SELECT * FROM scores WHERE kind=?", [kind]
    if set_name is not None:
        sql, args = sql + " AND set_name=?", args + [set_name]
    if prompt_ref is not None:
        sql, args = sql + " AND prompt_ref=?", args + [prompt_ref]
    return conn.execute(sql + " ORDER BY sim_time, message_id", args).fetchall()


def tickets(rows) -> list:
    return [r for r in rows if not r["is_chatter"]]


def _mean(vals: list[int]) -> float | None:
    return sum(vals) / len(vals) if vals else None


def joint_accuracy(rows) -> float | None:
    """Ticket rows only; `needs_human` and a ticket called a non-ticket are already stored as wrong."""
    return _mean([r["joint_ok"] for r in tickets(rows)])


def area_accuracy(rows) -> float | None:
    return _mean([r["area_ok"] for r in tickets(rows)])


def priority_accuracy(rows) -> float | None:
    return _mean([r["priority_ok"] for r in tickets(rows)])


def owner_accuracy(rows) -> float | None:
    return _mean([r["owner_ok"] for r in tickets(rows) if r["owner_ok"] is not None])


def false_positive_rate(rows) -> float | None:
    """Share of chatter messages for which the bot created an issue."""
    return _mean([r["false_positive"] for r in rows if r["is_chatter"] and r["false_positive"] is not None])


def per_area_accuracy(rows) -> dict[str, tuple[float, int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for r in tickets(rows):
        groups[r["truth_area"]].append(r["joint_ok"])
    return {a: (sum(v) / len(v), len(v)) for a, v in sorted(groups.items())}


def weekly_series(rows, week1_start: str) -> list[tuple[int, float, int]]:
    """(week number, joint accuracy, tickets) per simulated week."""
    start = parse_time(week1_start)
    groups: dict[int, list[int]] = defaultdict(list)
    for r in tickets(rows):
        groups[(parse_time(r["sim_time"]) - start).days // 7 + 1].append(r["joint_ok"])
    return [(w, sum(v) / len(v), len(v)) for w, v in sorted(groups.items())]


@dataclass(frozen=True)
class Recovery:
    pre_level: float | None
    tickets_to_recover: int | None  # None: never recovered (censored)
    censored_at: int  # number of tickets observed after the drift


def recovery(rows, drift_time: str, week1_start: str, pre_weeks: int, window: int, tolerance_points: float) -> Recovery:
    """Tickets after the drift until the rolling `window` joint accuracy first reaches pre-level minus the tolerance.

    The pre-drift level is the mean joint accuracy over the `pre_weeks` weeks before the drift.
    The first window-1 tickets after the drift mix versions; an arm that never reaches the level is censored.
    """
    drift = parse_time(drift_time)
    pre_start = fmt_time(drift - timedelta(weeks=pre_weeks))
    ts = tickets(rows)
    pre = [r["joint_ok"] for r in ts if pre_start <= r["sim_time"] < drift_time]
    post = [r["joint_ok"] for r in ts if r["sim_time"] >= drift_time]
    level = _mean(pre)
    if level is None:
        return Recovery(None, None, len(post))
    target = level - tolerance_points / 100.0
    for n in range(window, len(post) + 1):
        if sum(post[n - window : n]) / window >= target:
            return Recovery(level, n, len(post))
    return Recovery(level, None, len(post))
