"""The admin writer: the only code that writes team.yaml. Every write is logged."""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from rsi.db import log
from rsi.ownership.team import load_team


class NotAdmin(Exception):
    pass


def init_team(root: Path, source: Path, conn: sqlite3.Connection, actor: str, sim_time: str | None = None) -> None:
    shutil.copyfile(source, root / "team.yaml")
    log(conn, actor, "init_team", f"version {load_team(root / 'team.yaml').version} from {source.name}", sim_time)


def replace_team(root: Path, source: Path, conn: sqlite3.Connection, actor: str, sim_time: str) -> int:
    """Replace team.yaml wholesale. Only a lead (rank 4) in the current team may do it. Returns the new version."""
    current = load_team(root / "team.yaml")
    rank = current.rank(actor)
    if rank is None or rank < 4:
        raise NotAdmin(actor)
    shutil.copyfile(source, root / "team.yaml")
    new = load_team(root / "team.yaml")
    log(conn, actor, "replace_team", f"version {current.version} -> {new.version} from {source.name}", sim_time)
    return new.version
