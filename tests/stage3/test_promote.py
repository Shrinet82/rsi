import json
import os

import pytest

from rsi.config import REPO_ROOT
from rsi.db import init_episode_db, insert
from rsi.interfaces import KillRefused
from rsi.promoter import promote as pr
from rsi.promoter.assemble import assemble

BASE = REPO_ROOT / "prompts" / "baseline.md"
T = "2027-02-01T00:00:00"


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "A_1"
    r.mkdir()
    conn = init_episode_db(r / "rsi.db")
    pr.init_bundle(r, BASE, conn, T)
    insert(conn, "improvement_runs", run_id="r1", attempt=1, started_sim_time=T, status="running")
    for i in range(3):  # the winner's gate A rows
        insert(conn, "scores", kind="gate_a", set_name="gate_a_v1", prompt_ref="r1:c2", run_id="r1", message_id=f"a{i}",
               policy_version=1, is_chatter=0, needs_human=0, joint_ok=i % 2, sim_time=T)
    return r, conn


def do_promote(r, conn, kill_root=None):
    text = assemble(BASE.read_text(), "A new editable text for the sorting prompt.")
    return pr.promote(r, conn, "r1", "c2", "minimal", text, "0001", "gate_a_v1", {"n": 3, "incumbent": 0.1, "candidate": 0.5},
                      {"n": 120, "incumbent": 0.3, "candidate": 0.4, "gain": 10.0, "p": 0.01}, T, kill_root)


def test_init_bundle_creates_0001_and_active(root):
    r, conn = root
    assert pr.read_active(r) == "0001"
    meta = json.loads((r / "prompts/bundles/0001/meta.json").read_text())
    assert meta["source"] == "baseline.md" and meta["parent"] is None and len(meta["prompt_sha256"]) == 64


def test_promotion_moves_the_pointer_by_rename_and_writes_bundle_and_meta(root, monkeypatch):
    r, conn = root
    renames = []
    real = os.replace
    monkeypatch.setattr(pr.os, "replace", lambda a, b: (renames.append((os.path.basename(a), os.path.basename(b))), real(a, b))[1])
    assert do_promote(r, conn, kill_root=r) == "0002"
    assert renames == [("ACTIVE.tmp", "ACTIVE")] and pr.read_active(r) == "0002"
    meta = json.loads((r / "prompts/bundles/0002/meta.json").read_text())
    assert meta["parent"] == "0001" and meta["candidate_id"] == "c2" and meta["gate_b"]["gain"] == 10.0 and meta["run_id"] == "r1"
    assert (r / "prompts/bundles/0002/prompt.md").read_text().count("A new editable text") == 1
    assert not (r / "prompts" / "ACTIVE.tmp").exists()


def test_the_winners_gate_a_rows_are_copied_for_the_new_incumbent(root):
    r, conn = root
    do_promote(r, conn, kill_root=r)
    rows = conn.execute("SELECT message_id, joint_ok FROM scores WHERE kind='gate_a' AND prompt_ref='0002' ORDER BY message_id").fetchall()
    assert [tuple(x) for x in rows] == [("a0", 0), ("a1", 1), ("a2", 0)]
    assert conn.execute("SELECT COUNT(*) FROM scores WHERE prompt_ref='r1:c2'").fetchone()[0] == 3  # the originals stay


def test_kill_file_refuses_before_anything_changes(root):
    r, conn = root
    (r / "runs").mkdir()
    (r / "runs" / "KILL").write_text("")
    with pytest.raises(KillRefused):
        do_promote(r, conn, kill_root=r)
    assert pr.read_active(r) == "0001" and not (r / "prompts/bundles/0002").exists()
    assert conn.execute("SELECT COUNT(*) FROM promotions").fetchone()[0] == 0


def test_crash_during_the_rename_leaves_the_old_pointer_and_reconcile_repairs_it(root, monkeypatch):
    r, conn = root
    monkeypatch.setattr(pr.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("crash")))
    with pytest.raises(OSError):
        do_promote(r, conn, kill_root=r)
    assert pr.read_active(r) == "0001"  # a stray ACTIVE.tmp is ignored
    monkeypatch.undo()
    assert pr.reconcile_active(r, conn) == "0002" and pr.read_active(r) == "0002"
    assert pr.reconcile_active(r, conn) is None  # idempotent


def test_record_outcome_writes_one_row_per_attempt_for_every_status(root):
    r, conn = root
    for i, status in enumerate(("rejected", "halted", "failed"), start=2):
        insert(conn, "improvement_runs", run_id=f"r{i}", attempt=i, started_sim_time=T, status=status)
        pr.record_outcome(conn, f"r{i}", status, "0001", T, reason="x")
    got = {x["run_id"]: x["status"] for x in conn.execute("SELECT run_id, status FROM promotions")}
    assert got == {"r2": "rejected", "r3": "halted", "r4": "failed"}


def test_next_bundle_id_counts_up(root):
    r, _ = root
    assert pr.next_bundle_id(r) == "0002"
    (r / "prompts/bundles/0002").mkdir()
    assert pr.next_bundle_id(r) == "0003"
