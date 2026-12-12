"""The kill file stops the next proposer call, the next gate batch and the pointer move; the attempt ends halted."""
import json

import pytest

from rsi.config import REPO_ROOT
from rsi.interfaces import KillRefused
from rsi.optimizer.propose import propose
from rsi.promoter import promote as pr
from rsi.providers.fake import FakeProvider

SUM = (REPO_ROOT / "prompts/templates/proposer_summarize.md").read_text()
REW = (REPO_ROOT / "prompts/templates/proposer_rewrite.md").read_text()
EDIT = "Decide whether the message is a work item. Pick the best area."


def input_file(tmp_path):
    p = tmp_path / "in" / "optimizer_input.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"label_id": "l0", "predicted_area": "general", "predicted_priority": "P3", "final_area": "sync",
                             "final_priority": "P2", "excerpt": "sync problem"}) + "\n")
    return p


def kill(root):
    (root / "runs").mkdir(exist_ok=True)
    (root / "runs" / "KILL").write_text("")


def test_kill_created_before_the_second_proposer_call_stops_the_rest(tmp_path):
    calls = []

    class Killing(FakeProvider):
        def complete(self, request):
            calls.append(request.repeat_index)
            if len(calls) == 2:
                kill(tmp_path)  # created mid-run, after the summarize call and the first rewrite call
            return super().complete(request)

    fake = Killing(lambda t: {"correct": (True, "sync", "P2"), "wrong": (True, "sync", "P2")}, 1.0)
    with pytest.raises(KillRefused):
        propose(fake, "e", "r1", tmp_path / "q", EDIT, ["sync"], [], SUM, REW, input_file(tmp_path), kill_root=tmp_path)
    assert len(calls) == 2


def test_removing_the_kill_file_allows_the_next_attempt(tmp_path):
    kill(tmp_path)
    fake = FakeProvider(lambda t: {"correct": (True, "sync", "P2"), "wrong": (True, "sync", "P2")}, 1.0)
    args = (fake, "e", "r1", tmp_path / "q", EDIT, ["sync"], [], SUM, REW, input_file(tmp_path))
    with pytest.raises(KillRefused):
        propose(*args, kill_root=tmp_path)
    (tmp_path / "runs" / "KILL").unlink()
    assert len(propose(*args, kill_root=tmp_path)) == 3


def test_the_pointer_move_is_refused_too(tmp_path):
    from rsi.db import init_episode_db, insert

    r = tmp_path / "A_1"
    r.mkdir()
    conn = init_episode_db(r / "rsi.db")
    pr.init_bundle(r, REPO_ROOT / "prompts" / "baseline.md", conn, "2027-01-04T00:00:00")
    insert(conn, "improvement_runs", run_id="r1", attempt=1, started_sim_time="t", status="running")
    kill(r)
    with pytest.raises(KillRefused):
        pr.promote(r, conn, "r1", "c1", None, "x", "0001", "gate_a_v1", {}, {}, "2027-01-05T00:00:00", kill_root=r)
    assert pr.read_active(r) == "0001"
