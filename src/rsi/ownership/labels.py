"""Label derivation and the one staleness function (design.md: Seniority rule, Label eligibility)."""
from __future__ import annotations

import sqlite3

from rsi.db import insert
from rsi.interfaces import add_hours, parse_time
from rsi.ownership.authority import effective_time
from rsi.ownership.team import Team, TeamHistory


def derive_labels(conn: sqlite3.Connection, history: TeamHistory, now: str, settle_hours: int) -> list[str]:
    """Create labels for messages whose last effectively-applied override qualifies and has settled."""
    made: list[str] = []
    msgs = conn.execute(
        "SELECT DISTINCT o.message_id FROM overrides o WHERE NOT EXISTS (SELECT 1 FROM labels l WHERE l.message_id=o.message_id)"
    ).fetchall()
    for m in msgs:
        mid = m["message_id"]
        best = None
        for ov in conn.execute("SELECT * FROM overrides WHERE message_id=? ORDER BY override_id", (mid,)):
            t = effective_time(conn, ov)
            if t is None:
                continue
            key = (parse_time(t), ov["override_id"])
            if best is None or key > best[0]:
                best = (key, ov, t)
        if best is None:
            continue
        _, ov, t = best
        if ov["reason"] != "bot_wrong":
            continue
        if parse_time(now) < parse_time(add_hours(t, settle_hours)):
            continue
        dec = conn.execute("SELECT * FROM decisions WHERE message_id=?", (mid,)).fetchone()
        asg = conn.execute("SELECT * FROM assignments WHERE message_id=?", (mid,)).fetchone()
        if asg["area"] is None or asg["priority"] is None:
            continue
        team = history.at(t)
        rank = ov["actor_rank"] or 0
        owns = ov["actor"] in {team.owner(dec["area"]), team.owner(asg["area"])}
        if not (owns or rank >= 3):
            continue
        lid = f"l_{mid}"
        insert(conn, "labels", label_id=lid, message_id=mid, last_override_id=ov["override_id"], final_area=asg["area"],
               final_priority=asg["priority"], policy_version=dec["policy_version"], eligible_at=add_hours(t, settle_hours))
        made.append(lid)
    return made


def current_labels(conn: sqlite3.Connection, team: Team) -> list[dict]:
    """Labels whose final area is in the present area list, newest first (the staleness rule)."""
    rows = conn.execute(
        "SELECT l.*, m.text AS text, d.area AS predicted_area, d.priority AS predicted_priority "
        "FROM labels l JOIN messages m ON m.message_id=l.message_id JOIN decisions d ON d.message_id=l.message_id "
        "ORDER BY l.eligible_at DESC, l.label_id"
    ).fetchall()
    return [dict(r) for r in rows if r["final_area"] in team.areas]
