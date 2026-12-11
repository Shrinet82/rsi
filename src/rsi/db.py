"""SQLite access: pragmas, schema creation, append-only triggers, small insert helpers."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

APPEND_ONLY_EPISODE = (
    "messages", "decisions", "overrides", "override_resolutions", "labels", "label_uses", "scores", "promotions", "audit_log",
)
APPEND_ONLY_CALLS = ("calls",)
_HERE = Path(__file__).resolve().parent


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a connection in autocommit mode (callers use explicit BEGIN/COMMIT)."""
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _triggers(conn: sqlite3.Connection, tables: tuple[str, ...]) -> None:
    for t in tables:
        conn.execute(
            f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} "
            f"BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END"
        )
        conn.execute(
            f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} "
            f"BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END"
        )


def init_episode_db(path: Path | str) -> sqlite3.Connection:
    conn = connect(path)
    conn.executescript((_HERE / "schema.sql").read_text())
    _triggers(conn, APPEND_ONLY_EPISODE)
    return conn


def init_calls_db(path: Path | str) -> sqlite3.Connection:
    conn = connect(path)
    conn.executescript((_HERE / "calls_schema.sql").read_text())
    _triggers(conn, APPEND_ONLY_CALLS)
    return conn


def insert(conn: sqlite3.Connection, table: str, **cols: Any) -> None:
    names = ", ".join(cols)
    marks = ", ".join("?" for _ in cols)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(cols.values()))


def insert_scores(conn: sqlite3.Connection, rows: list) -> None:
    for r in rows:
        insert(
            conn, "scores", kind=r.kind, set_name=r.set_name, prompt_ref=r.prompt_ref, run_id=r.run_id,
            message_id=r.message_id, policy_version=r.policy_version, is_chatter=r.is_chatter,
            truth_area=r.truth_area, truth_priority=r.truth_priority, truth_owner=r.truth_owner,
            pred_is_ticket=r.pred_is_ticket, pred_area=r.pred_area, pred_priority=r.pred_priority,
            pred_owner=r.pred_owner, needs_human=r.needs_human, area_ok=r.area_ok, priority_ok=r.priority_ok,
            owner_ok=r.owner_ok, joint_ok=r.joint_ok, false_positive=r.false_positive, sim_time=r.sim_time,
        )


def log(conn: sqlite3.Connection, actor: str, action: str, detail: str, sim_time: str | None = None) -> None:
    insert(conn, "audit_log", at=datetime.now().isoformat(timespec="seconds"), sim_time=sim_time,
           actor=actor, action=action, detail=detail)


class Tx:
    """`with Tx(conn):` runs one explicit transaction, rolling back on any exception."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
