"""Prompt bundles and the active-prompt pointer. Stage 1 holds `init_bundle` and `record_outcome`; Stage 3 adds the pointer move."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

from rsi.db import insert, log


def bundle_dir(root: Path, bundle_id: str) -> Path:
    return root / "prompts" / "bundles" / bundle_id


def read_active(root: Path) -> str:
    return (root / "prompts" / "ACTIVE").read_text().strip()


def prompt_text(root: Path, bundle_id: str | None = None) -> str:
    return (bundle_dir(root, bundle_id or read_active(root)) / "prompt.md").read_text()


def init_bundle(root: Path, baseline: Path, conn: sqlite3.Connection, sim_time: str) -> str:
    """Create bundle 0001 from the baseline prompt and point ACTIVE at it."""
    d = bundle_dir(root, "0001")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(baseline, d / "prompt.md")
    sha = hashlib.sha256((d / "prompt.md").read_bytes()).hexdigest()
    (d / "meta.json").write_text(json.dumps({"bundle_id": "0001", "parent": None, "created_sim_time": sim_time,
                                             "source": "baseline.md", "prompt_sha256": sha}, indent=2))
    (root / "prompts").mkdir(exist_ok=True)
    (root / "prompts" / "ACTIVE").write_text("0001\n")
    log(conn, "promoter", "init_bundle", f"0001 from {baseline.name} sha256 {sha[:12]}", sim_time)
    return "0001"


def record_outcome(conn: sqlite3.Connection, run_id: str, status: str, from_bundle: str, sim_time: str,
                   to_bundle: str | None = None, candidate_id: str | None = None, variant: str | None = None,
                   gate_a_scores: dict | None = None, gate_b_gain: float | None = None, gate_b_p: float | None = None,
                   reason: str | None = None) -> None:
    """Write the single `promotions` row of an attempt, whatever its outcome."""
    insert(conn, "promotions", promotion_id=f"p_{run_id}", run_id=run_id, from_bundle=from_bundle, to_bundle=to_bundle,
           candidate_id=candidate_id, variant=variant, gate_a_scores=None if gate_a_scores is None else json.dumps(gate_a_scores),
           gate_b_gain=gate_b_gain, gate_b_p=gate_b_p, status=status, reason=reason, sim_time=sim_time)
