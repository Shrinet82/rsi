"""The kill file: `runs/KILL`. If it exists, optimizer calls, gate scoring batches and pointer moves are refused."""
from __future__ import annotations

from pathlib import Path

from rsi.config import REPO_ROOT
from rsi.interfaces import KillRefused


def kill_path(root: Path = REPO_ROOT) -> Path:
    return root / "runs" / "KILL"


def is_killed(root: Path = REPO_ROOT) -> bool:
    return kill_path(root).exists()


def check(root: Path = REPO_ROOT) -> None:
    if is_killed(root):
        raise KillRefused()
