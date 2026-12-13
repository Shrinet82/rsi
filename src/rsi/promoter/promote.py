"""Prompt bundles and the active-prompt pointer. Stage 1 holds `init_bundle` and `record_outcome`; Stage 3 adds the pointer move."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from pathlib import Path

from rsi import kill
from rsi.db import Tx, insert, log


def bundle_dir(root: Path, bundle_id: str) -> Path:
    return root / "prompts" / "bundles" / bundle_id


def read_active(root: Path) -> str:
    return (root / "prompts" / "ACTIVE").read_text().strip()


def prompt_text(root: Path, bundle_id: str | None = None) -> str:
    return (bundle_dir(root, bundle_id or read_active(root)) / "prompt.md").read_text()


def init_bundle(root: Path, baseline: Path, conn: sqlite3.Connection, sim_time: str, files: dict[str, str] | None = None) -> str:
    """Create bundle 0001 from the baseline prompt (plus any extra files, such as arm E's settings) and point ACTIVE at it."""
    d = bundle_dir(root, "0001")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(baseline, d / "prompt.md")
    for name, content in (files or {}).items():
        (d / name).write_text(content)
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


# ---- Stage 3: the pointer move -------------------------------------------------------------------------
def next_bundle_id(root: Path) -> str:
    existing = [int(p.name) for p in (root / "prompts" / "bundles").iterdir() if p.name.isdigit()]
    return f"{max(existing) + 1:04d}"


def _copy_gate_a_rows(conn: sqlite3.Connection, set_name: str, old_ref: str, new_ref: str) -> None:
    """Give the new incumbent stored gate A rows (copies of the winner's), so the next attempt reuses them."""
    conn.execute(
        "INSERT INTO scores (kind, set_name, prompt_ref, run_id, message_id, policy_version, is_chatter, truth_area, truth_priority, "
        "truth_owner, pred_is_ticket, pred_area, pred_priority, pred_owner, needs_human, area_ok, priority_ok, owner_ok, joint_ok, "
        "false_positive, sim_time) SELECT kind, set_name, ?, run_id, message_id, policy_version, is_chatter, truth_area, "
        "truth_priority, truth_owner, pred_is_ticket, pred_area, pred_priority, pred_owner, needs_human, area_ok, priority_ok, "
        "owner_ok, joint_ok, false_positive, sim_time FROM scores WHERE kind='gate_a' AND set_name=? AND prompt_ref=?",
        (new_ref, set_name, old_ref))


def promote(root: Path, conn: sqlite3.Connection, run_id: str, candidate_id: str, variant: str | None, prompt: str,
            parent: str, gate_a_set: str, gate_a: dict, gate_b: dict, sim_time: str, kill_root: Path | None = None,
            files: dict[str, str] | None = None) -> str:
    """Create the new bundle and move ACTIVE. Raises KillRefused (before anything changes) if the kill file exists.

    Order: kill check, bundle files, one transaction (promotions row and gate A copies), then the atomic rename of ACTIVE.
    """
    kill.check(kill_root) if kill_root is not None else kill.check()
    bid = next_bundle_id(root)
    d = bundle_dir(root, bid)
    d.mkdir(parents=True)
    (d / "prompt.md").write_text(prompt)
    for name, content in (files or {}).items():
        (d / name).write_text(content)
    sha = hashlib.sha256(prompt.encode()).hexdigest()
    (d / "meta.json").write_text(json.dumps({
        "bundle_id": bid, "parent": parent, "created_sim_time": sim_time, "run_id": run_id, "candidate_id": candidate_id,
        "variant": variant, "prompt_sha256": sha, "gate_a": gate_a, "gate_b": gate_b}, indent=2))
    with Tx(conn):
        record_outcome(conn, run_id, "promoted", parent, sim_time, to_bundle=bid, candidate_id=candidate_id, variant=variant,
                       gate_a_scores=gate_a, gate_b_gain=gate_b.get("gain"), gate_b_p=gate_b.get("p"), reason="passed")
        _copy_gate_a_rows(conn, gate_a_set, f"{run_id}:{candidate_id}", bid)
        log(conn, "promoter", "promote", f"{parent} -> {bid} via {run_id}:{candidate_id}", sim_time)
    set_active(root, bid)
    return bid


def set_active(root: Path, bundle_id: str) -> None:
    """Atomic pointer move: write a temporary file, then rename it over ACTIVE."""
    tmp = root / "prompts" / "ACTIVE.tmp"
    tmp.write_text(bundle_id + "\n")
    os.replace(tmp, root / "prompts" / "ACTIVE")


def reconcile_active(root: Path, conn: sqlite3.Connection) -> str | None:
    """After a crash between the committed promotion and the rename, point ACTIVE at the latest promoted bundle."""
    row = conn.execute("SELECT to_bundle FROM promotions WHERE status='promoted' ORDER BY promotion_id DESC LIMIT 1").fetchone()
    if row is None or read_active(root) == row["to_bundle"]:
        return None
    set_active(root, row["to_bundle"])
    return row["to_bundle"]
