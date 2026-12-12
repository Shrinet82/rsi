"""Failure paths of an improvement attempt: each leaves the right rows, and only some stop the episode."""
import json
import sqlite3

from rsi.config import REPO_ROOT, load_config
from rsi.interfaces import ModelResponse, ProviderError, ProviderPaused
from rsi.sim import runner as runner_mod
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"
OV = {"trigger_min_labels": 5, "trigger_min_gap_weeks": 1}


def go(repo, provider_cls=None, resume=False, monkeypatch=None, **ov):
    if provider_cls is not None:
        monkeypatch.setattr(runner_mod, "FakeProvider", provider_cls)
    cfg = load_config(profile="small", overrides={**OV, **ov})
    return Runner(cfg, "e", "fake", FIX, 0.55, root=repo, resume=resume).run_seed(101, ["C"])


def db(repo):
    c = sqlite3.connect(repo / "runs/e/C_101/rsi.db")
    c.row_factory = sqlite3.Row
    return c


BASE = runner_mod.FakeProvider


def test_gate_scoring_errors_fail_the_attempt_but_not_the_episode(repo_root, monkeypatch):
    class GateErrors(BASE):
        def complete(self, request):
            if request.caller == "gate":
                raise ProviderError("timeout", "injected")
            return super().complete(request)

    assert go(repo_root, GateErrors, monkeypatch=monkeypatch)["status"] == "done"
    c = db(repo_root)
    assert c.execute("SELECT status FROM improvement_runs ORDER BY attempt").fetchone()[0] == "failed"
    p = c.execute("SELECT status, reason FROM promotions").fetchone()
    assert p["status"] == "failed" and "ScoringAborted" in p["reason"]
    assert c.execute("SELECT COUNT(*) FROM label_uses").fetchone()[0] == 0
    assert (repo_root / "runs/e/C_101/prompts/ACTIVE").read_text().strip() == "0001"


def test_a_failed_attempt_consumes_its_gate_b_block_and_the_next_attempt_takes_the_following_one(repo_root, monkeypatch):
    class FirstAttemptFails(BASE):
        def complete(self, request):
            if request.caller == "gate" and request.run_id.endswith("_1"):
                raise ProviderError("timeout", "injected")
            return super().complete(request)

    go(repo_root, FirstAttemptFails, monkeypatch=monkeypatch)
    c = db(repo_root)
    runs = [tuple(r) for r in c.execute("SELECT attempt, status FROM improvement_runs ORDER BY attempt")]
    assert runs[0] == (1, "failed") and len(runs) == 2  # the cap in the small profile is two attempts, failures included
    assert runs[1][0] == 2
    ids = [json.loads(x)["message_id"] for x in (repo_root / "data/sets/e/101/gate_b_pool.jsonl").read_text().splitlines()]
    scored = {r[0] for r in c.execute("SELECT message_id FROM scores WHERE kind='gate_b'")}
    assert runs[1][1] in ("promoted", "rejected")
    assert scored and scored <= set(ids[12:24])  # attempt 2 used block 2, not block 1


def test_a_proposer_that_returns_no_json_fails_the_attempt(repo_root, monkeypatch):
    class NoJson(BASE):
        def complete(self, request):
            if request.caller == "proposer":
                return ModelResponse("not json", None, "fake", "fake-1", 1, False, "c")
            return super().complete(request)

    assert go(repo_root, NoJson, monkeypatch=monkeypatch)["status"] == "done"
    p = db(repo_root).execute("SELECT status, reason FROM promotions").fetchone()
    assert p["status"] == "failed" and "ProposerFailed" in p["reason"]


def test_the_proposer_cap_stops_the_episode_after_failing_the_attempt(repo_root):
    res = go(repo_root, cap_proposer_per_run=1)
    assert res["status"] == "failed"
    c = db(repo_root)
    assert c.execute("SELECT status FROM improvement_runs").fetchone()[0] == "failed"
    assert c.execute("SELECT status FROM promotions").fetchone()[0] == "failed"
    assert c.execute("SELECT status FROM episodes").fetchone()[0] == "failed"


def test_a_provider_pause_mid_attempt_interrupts_it_and_the_resume_runs_the_same_attempt_again(repo_root, monkeypatch):
    class PausesInGate(BASE):
        paused = False

        def complete(self, request):
            if request.caller == "gate" and not PausesInGate.paused:
                PausesInGate.paused = True
                raise ProviderPaused("usage_cap")
            return super().complete(request)

    assert go(repo_root, PausesInGate, monkeypatch=monkeypatch)["status"] == "paused"
    c = db(repo_root)
    row = c.execute("SELECT run_id, status FROM improvement_runs").fetchone()
    assert row["status"] == "interrupted"
    assert c.execute("SELECT COUNT(*) FROM promotions").fetchone()[0] == 0 and c.execute("SELECT COUNT(*) FROM label_uses").fetchone()[0] == 0
    assert not (repo_root / "runs/e/C_101/quarantine" / row["run_id"]).exists()
    logged = c.execute("SELECT detail FROM audit_log WHERE action='episode_paused'").fetchone()
    assert logged is not None and "usage_cap" in logged[0]  # the reason for a pause is recorded
    c.close()
    monkeypatch.setattr(runner_mod, "FakeProvider", BASE)
    assert go(repo_root, resume=True)["status"] == "done"
    c = db(repo_root)
    assert c.execute("SELECT status FROM improvement_runs WHERE run_id=?", (row["run_id"],)).fetchone()[0] in ("promoted", "rejected")
    assert c.execute("SELECT COUNT(*) FROM promotions WHERE run_id=?", (row["run_id"],)).fetchone()[0] == 1


def test_a_kill_file_during_an_attempt_halts_it_and_leaves_triage_running(repo_root, monkeypatch):
    class KillsAtTheFirstProposerCall(BASE):
        def complete(self, request):
            if request.caller == "proposer":
                (repo_root / "runs").mkdir(exist_ok=True)
                (repo_root / "runs" / "KILL").write_text("")
            return super().complete(request)

    assert go(repo_root, KillsAtTheFirstProposerCall, monkeypatch=monkeypatch)["status"] == "done"
    c = db(repo_root)
    assert c.execute("SELECT status FROM improvement_runs").fetchone()[0] == "halted"
    assert c.execute("SELECT status, reason FROM promotions").fetchone()["reason"] == "kill"
    assert c.execute("SELECT COUNT(*) FROM label_uses").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 36  # the stream continued to the end
