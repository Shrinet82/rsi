"""The seniority rule (design.md): decide, apply, resolve, sweep."""
from __future__ import annotations

import sqlite3
from datetime import timedelta

from rsi.db import insert
from rsi.interfaces import OverrideEvent, add_days, add_hours, fmt_time, parse_time
from rsi.ownership.team import Team


def decide(actor: str, actor_rank: int | None, setter: str, setter_rank: int, recent_applied: int, limit: int) -> str:
    """Return 'applied', 'contested' or 'rejected' for one override (rules 1 to 5, in order)."""
    if actor_rank is None:
        return "rejected"
    if actor_rank > setter_rank:
        return "applied"
    if actor == setter:
        return "applied"
    if actor_rank == setter_rank:
        return "contested" if recent_applied >= limit else "applied"
    return "contested"


def _assignment(conn: sqlite3.Connection, message_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM assignments WHERE message_id=?", (message_id,)).fetchone()
    if row is None:
        raise KeyError(f"no assignment for {message_id}")
    return row


def apply_fields(conn: sqlite3.Connection, ov: sqlite3.Row, team: Team, at_time: str) -> None:
    """Apply an effectively-applied override to `assignments` and make its actor the setter."""
    cur = _assignment(conn, ov["message_id"])
    area = ov["new_area"] if ov["new_area"] is not None else cur["area"]
    priority = ov["new_priority"] if ov["new_priority"] is not None else cur["priority"]
    if ov["new_owner"] is not None:
        owner = ov["new_owner"]
    elif ov["new_area"] is not None:
        owner = team.owner(ov["new_area"])
    else:
        owner = cur["owner"]
    rank = ov["actor_rank"] if ov["actor_rank"] is not None else 0
    conn.execute(
        "UPDATE assignments SET area=?, priority=?, owner=?, set_by_actor=?, set_by_rank=?, updated_at=? WHERE message_id=?",
        (area, priority, owner, ov["actor"], rank, at_time, ov["message_id"]),
    )


def submit_override(conn: sqlite3.Connection, ev: OverrideEvent, team: Team, window_hours: int, limit: int) -> str:
    """Store one override with its outcome and apply it if effectively applied. Returns the outcome."""
    cur = _assignment(conn, ev.message_id)
    start = add_hours(ev.sim_time, -window_hours)
    recent = conn.execute(
        "SELECT COUNT(*) FROM overrides WHERE message_id=? AND outcome='applied' AND sim_time>? AND sim_time<=?",
        (ev.message_id, start, ev.sim_time),
    ).fetchone()[0]
    actor_rank = team.rank(ev.actor)
    outcome = decide(ev.actor, actor_rank, cur["set_by_actor"], cur["set_by_rank"], recent, limit)
    n = conn.execute("SELECT COUNT(*) FROM overrides WHERE message_id=?", (ev.message_id,)).fetchone()[0] + 1
    oid = ev.override_id or f"o_{ev.message_id}_{n}"
    insert(
        conn, "overrides", override_id=oid, message_id=ev.message_id, actor=ev.actor, actor_rank=actor_rank,
        set_by_actor_at_time=cur["set_by_actor"], set_by_rank_at_time=cur["set_by_rank"], sim_time=ev.sim_time,
        new_area=ev.new_area, new_priority=ev.new_priority, new_owner=ev.new_owner, reason=ev.reason, outcome=outcome,
    )
    if outcome == "applied":
        apply_fields(conn, conn.execute("SELECT * FROM overrides WHERE override_id=?", (oid,)).fetchone(), team, ev.sim_time)
    return outcome


def resolve(conn: sqlite3.Connection, override_id: str, resolver: str, resolution: str, sim_time: str, team: Team) -> bool:
    """Resolve an unresolved contested override as 'applied' or 'denied'. Returns False if the resolver may not."""
    ov = conn.execute("SELECT * FROM overrides WHERE override_id=?", (override_id,)).fetchone()
    if ov is None or ov["outcome"] != "contested":
        return False
    if conn.execute("SELECT 1 FROM override_resolutions WHERE override_id=?", (override_id,)).fetchone():
        return False
    cur = _assignment(conn, ov["message_id"])
    rank = team.rank(resolver)
    if rank is None or not (rank > cur["set_by_rank"] or resolver == cur["set_by_actor"]):
        return False
    insert(conn, "override_resolutions", override_id=override_id, resolved_by=resolver, resolver_rank=rank,
           sim_time=sim_time, resolution=resolution)
    if resolution == "applied":
        apply_fields(conn, ov, team, sim_time)
    return True


def sweep(conn: sqlite3.Connection, now: str, expiry_days: int) -> int:
    """Expire unresolved contested overrides older than `expiry_days`. Idempotent. Returns how many were expired."""
    rows = conn.execute(
        "SELECT override_id, sim_time FROM overrides o WHERE outcome='contested' "
        "AND NOT EXISTS (SELECT 1 FROM override_resolutions r WHERE r.override_id=o.override_id)"
    ).fetchall()
    n = 0
    for r in rows:
        due = add_days(r["sim_time"], expiry_days)
        if parse_time(due) <= parse_time(now):
            insert(conn, "override_resolutions", override_id=r["override_id"], resolved_by=None, resolver_rank=None,
                   sim_time=due, resolution="expired")
            n += 1
    return n


def effective_time(conn: sqlite3.Connection, ov: sqlite3.Row) -> str | None:
    """When the override took effect: its own time if applied, the resolution time if resolved applied, else None."""
    if ov["outcome"] == "applied":
        return ov["sim_time"]
    if ov["outcome"] == "contested":
        r = conn.execute("SELECT * FROM override_resolutions WHERE override_id=?", (ov["override_id"],)).fetchone()
        if r and r["resolution"] == "applied":
            return r["sim_time"]
    return None


__all__ = ["decide", "submit_override", "resolve", "sweep", "effective_time", "apply_fields", "timedelta", "fmt_time"]
