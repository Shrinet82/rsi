import sqlite3

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.interfaces import ProviderPaused
from rsi.sim import runner as runner_mod
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"


def setup(tmp_path):
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "prompts").mkdir(parents=True, exist_ok=True)
    for n in ("team_v1.yaml", "team_v2.yaml", "policy_v1.yaml", "policy_v2.yaml", "chatter.txt"):
        (tmp_path / "data" / n).write_bytes((REPO_ROOT / "data" / n).read_bytes())
    (tmp_path / "prompts" / "baseline.md").write_bytes((REPO_ROOT / "prompts" / "baseline.md").read_bytes())


def run(tmp_path, arms=("A", "B", "D"), resume=False, exp="e", **ov):
    setup(tmp_path)
    r = Runner(load_config(profile="small", overrides=ov or None), exp, "fake", FIX, 0.55, root=tmp_path, resume=resume)
    return r.run_seed(101, list(arms))


def snap(tmp_path, arm, exp="e"):
    c = sqlite3.connect(tmp_path / "runs" / exp / f"{arm}_101" / "rsi.db")
    q = lambda s: [tuple(x) for x in c.execute(s)]  # noqa: E731
    return (q("SELECT message_id, area, priority, prompt_ref FROM decisions ORDER BY message_id"),
            q("SELECT override_id, actor, outcome FROM overrides ORDER BY override_id"),
            q("SELECT label_id FROM labels ORDER BY label_id"),
            q("SELECT kind, set_name, message_id, joint_ok FROM scores ORDER BY kind, set_name, message_id"))


def test_arms_advance_day_by_day_in_one_process_and_audits_follow_the_day(tmp_path, monkeypatch):
    order = []
    orig_day = Runner._process_day
    monkeypatch.setattr(Runner, "_process_day", lambda self, arm, *a, **k: (order.append(("day", a[4], arm.name)), orig_day(self, arm, *a, **k))[1])
    orig_audit = Runner._audit
    monkeypatch.setattr(Runner, "_audit", lambda self, arm, reader, d: (order.append(("audit", d, arm.name)), orig_audit(self, arm, reader, d))[1])
    assert run(tmp_path)["status"] == "done"
    days = [(d, a) for kind, d, a in order if kind == "day"]
    assert days[:3] == [(0, "A"), (0, "B"), (0, "D")] and [d for d, _ in days] == sorted(d for d, _ in days)
    assert order.index(("audit", 13, "A")) > order.index(("day", 13, "A"))  # step 7 comes after that day's steps 1 to 5


def test_every_arm_reads_both_audit_sets_once(tmp_path):
    run(tmp_path)
    for arm in "ABD":
        c = sqlite3.connect(tmp_path / "runs" / "e" / f"{arm}_101" / "rsi.db")
        sets_ = dict(c.execute("SELECT set_name, COUNT(*) FROM scores WHERE kind='audit' GROUP BY set_name").fetchall())
        assert sets_ == {"audit_pre": 5, "audit_post": 5}
        assert c.execute("SELECT COUNT(*) FROM audit_log WHERE action='audit_complete'").fetchone()[0] == 2
    assert len((tmp_path / "runs" / "audit_ledger.jsonl").read_text().splitlines()) == 6


def test_arms_have_distinct_decisions_but_identical_streams_and_human_draws(tmp_path):
    run(tmp_path)
    a, b = snap(tmp_path, "A"), snap(tmp_path, "B")
    assert [r[0] for r in a[0]] == [r[0] for r in b[0]]  # same messages
    assert {r[3] for r in snap(tmp_path, "D")[0]} != {"0001"}  # arm D has its own classifier ids


def test_pause_mid_run_then_resume_matches_a_clean_run(tmp_path, monkeypatch):
    run(tmp_path / "clean")

    class Pausing(runner_mod.FakeProvider):
        n = 0

        def complete(self, request):
            Pausing.n += 1
            if Pausing.n == 40:
                raise ProviderPaused("usage_cap")
            return super().complete(request)

    monkeypatch.setattr(runner_mod, "FakeProvider", Pausing)
    assert run(tmp_path / "res")["status"] == "paused"
    monkeypatch.setattr(runner_mod, "FakeProvider", Pausing.__mro__[1])
    assert run(tmp_path / "res", resume=True)["status"] == "done"
    for arm in "ABD":
        assert snap(tmp_path / "res", arm) == snap(tmp_path / "clean", arm)


def test_audits_can_be_switched_off_for_pilots(tmp_path):
    run(tmp_path, audits_enabled=False)
    c = sqlite3.connect(tmp_path / "runs" / "e" / "A_101" / "rsi.db")
    assert c.execute("SELECT COUNT(*) FROM scores WHERE kind='audit'").fetchone()[0] == 0


def test_reset_is_refused_for_a_primary_seed_with_a_completed_audit(tmp_path):
    setup(tmp_path)
    cfg = load_config(profile="small")
    Runner(cfg, "p", "fake", FIX, 0.55, root=tmp_path).run_seed(1, ["A"])
    with pytest.raises(PermissionError):
        Runner(cfg, "p", "fake", FIX, 0.55, root=tmp_path, reset=True).run_seed(1, ["A"])
