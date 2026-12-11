import sqlite3

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.interfaces import ProviderPaused
from rsi.ownership import admin, authority, labels
from rsi.sim import runner as runner_mod
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"


def run(tmp_path, exp="e", seed=101, resume=False, acc=0.55, **kw):
    cfg = load_config(profile="small")
    r = Runner(cfg, exp, "fake", FIX, acc, root=tmp_path, resume=resume, **kw)
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    for name in ("team_v1.yaml", "team_v2.yaml", "policy_v1.yaml", "policy_v2.yaml", "chatter.txt"):
        (tmp_path / "data" / name).write_bytes((REPO_ROOT / "data" / name).read_bytes())
    (tmp_path / "prompts").mkdir(parents=True, exist_ok=True)
    (tmp_path / "prompts" / "baseline.md").write_bytes((REPO_ROOT / "prompts" / "baseline.md").read_bytes())
    return r, r.run_seed(seed, ["A"])


def db(tmp_path, exp="e", seed=101):
    c = sqlite3.connect(tmp_path / "runs" / exp / f"A_{seed}" / "rsi.db")
    c.row_factory = sqlite3.Row
    return c


def snapshot(c):
    q = lambda s: [tuple(r) for r in c.execute(s)]  # noqa: E731
    return (q("SELECT message_id, area, priority, owner, needs_human FROM decisions ORDER BY message_id"),
            q("SELECT override_id, actor, outcome, sim_time FROM overrides ORDER BY override_id"),
            q("SELECT label_id, final_area, final_priority FROM labels ORDER BY label_id"),
            q("SELECT message_id, joint_ok FROM scores ORDER BY message_id"))


def test_root_creation_writes_bundle_active_team_and_audit_rows(tmp_path):
    _, res = run(tmp_path)
    assert res["status"] == "done"
    root = tmp_path / "runs" / "e" / "A_101"
    assert (root / "prompts" / "ACTIVE").read_text().strip() == "0001"
    assert (root / "prompts" / "bundles" / "0001" / "meta.json").exists() and (root / "team.yaml").exists()
    acts = {r[0] for r in db(tmp_path).execute("SELECT action FROM audit_log")}
    assert {"init_team", "init_bundle", "replace_team"} <= acts


def test_drift_before_first_message_of_its_monday_and_versions_follow_posting_time(tmp_path):
    run(tmp_path)
    c = db(tmp_path)
    drift = "2027-01-18T00:00:00"  # drift_week 3 in the small profile
    log = c.execute("SELECT sim_time FROM audit_log WHERE action='replace_team'").fetchone()[0]
    assert log == drift
    for r in c.execute("SELECT sim_time, policy_version FROM decisions"):
        assert r["policy_version"] == (2 if r["sim_time"] >= drift else 1)
    for r in c.execute("SELECT s.policy_version, d.sim_time FROM scores s JOIN decisions d USING(message_id)"):
        assert r["policy_version"] == (2 if r["sim_time"] >= drift else 1)


def test_flush_days_are_processed(tmp_path):
    run(tmp_path)
    pos = db(tmp_path).execute("SELECT sim_position FROM episodes").fetchone()[0]
    assert pos == "2027-02-01"  # 4 weeks from 2027-01-04 is 28 days, plus 1 flush day


def test_day_order(tmp_path, monkeypatch):
    calls = []
    for mod, name in ((admin, "replace_team"), (authority, "submit_override"), (authority, "sweep"), (labels, "derive_labels")):
        orig = getattr(mod, name)
        monkeypatch.setattr(mod, name, (lambda o, n: lambda *a, **k: (calls.append(n), o(*a, **k))[1])(orig, name))
    from rsi.triage.service import TriageService

    orig_pb = TriageService.process_batch
    monkeypatch.setattr(TriageService, "process_batch", lambda self, *a, **k: (calls.append("post"), orig_pb(self, *a, **k))[1])
    run(tmp_path)
    first = calls.index("replace_team")
    assert calls[first + 1] == "post"  # drift, then post
    day = calls[first : first + 8]
    assert day.index("post") < day.index("sweep") < day.index("derive_labels")
    assert all(calls.index(x) > calls.index("post") for x in ("sweep", "derive_labels"))


def test_crash_mid_day_rolls_the_day_back(tmp_path, monkeypatch):
    n = {"i": 0}
    orig = labels.derive_labels

    def boom(*a, **k):
        n["i"] += 1
        if n["i"] == 5:
            raise RuntimeError("crash")
        return orig(*a, **k)

    monkeypatch.setattr(labels, "derive_labels", boom)
    with pytest.raises(RuntimeError):
        run(tmp_path)
    c = db(tmp_path)
    assert c.execute("SELECT sim_position FROM episodes").fetchone()[0] == "2027-01-07"  # days 1 to 4 completed
    assert c.execute("SELECT status FROM episodes").fetchone()[0] == "failed"
    last = c.execute("SELECT MAX(posted_at) FROM messages").fetchone()[0]
    assert last < "2027-01-08T00:00:00"  # the crashed day left no rows


def test_pause_then_resume_matches_a_clean_run_without_repeating_calls(tmp_path, monkeypatch):
    run(tmp_path / "clean", exp="e")
    clean = snapshot(db(tmp_path / "clean"))

    class Pausing(runner_mod.FakeProvider):
        n = 0

        def complete(self, request):
            Pausing.n += 1
            if Pausing.n == 15:
                raise ProviderPaused("usage_cap")
            return super().complete(request)

    monkeypatch.setattr(runner_mod, "FakeProvider", Pausing)
    _, res = run(tmp_path / "res", exp="e")
    assert res["status"] == "paused"
    first_calls = sqlite3.connect(tmp_path / "res" / "runs" / "e" / "calls_101.db").execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    monkeypatch.setattr(runner_mod, "FakeProvider", runner_mod.FakeProvider.__mro__[1])
    _, res = run(tmp_path / "res", exp="e", resume=True)
    assert res["status"] == "done"
    assert snapshot(db(tmp_path / "res")) == clean
    total = sqlite3.connect(tmp_path / "res" / "runs" / "e" / "calls_101.db").execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    assert total == sqlite3.connect(tmp_path / "clean" / "runs" / "e" / "calls_101.db").execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    assert first_calls < total


def test_same_seed_gives_identical_rows(tmp_path):
    run(tmp_path / "a", exp="e")
    run(tmp_path / "b", exp="e")
    assert snapshot(db(tmp_path / "a")) == snapshot(db(tmp_path / "b"))


def test_existing_root_needs_resume_or_reset(tmp_path):
    run(tmp_path)
    with pytest.raises(FileExistsError):
        run(tmp_path)
    _, res = run(tmp_path, reset=True)
    assert res["status"] == "done"
