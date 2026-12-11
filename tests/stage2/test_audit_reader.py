import json

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.db import init_episode_db
from rsi.experiment.audit_reader import AuditRefused, AuditReader, scheduled_day_index
from rsi.interfaces import Classification, ClassifyContext, ProviderPaused
from rsi.sim import sets
from rsi.sim.policy import PolicySet
from rsi.sim.tickets import load_dataset

FIX = REPO_ROOT / "tests/fixtures/tickets_small.jsonl"
DRIFT = "2027-01-18T00:00:00"


class Clf:
    def __init__(self, fail_after=None):
        self.n, self.fail_after = 0, fail_after

    def classify(self, text, ctx):
        self.n += 1
        if self.fail_after is not None and self.n > self.fail_after:
            raise ProviderPaused("usage_cap")
        return Classification(True, "sync", "P2", False, "0001", "h")


def make(tmp_path, seed=101, exp="e", cfg=None, ledger=None):
    cfg = cfg or load_config(profile="small", overrides={"gate_batch_size": 2})
    bundle = sets.ensure_sets(load_dataset(FIX), cfg, seed, exp, "h", tmp_path / "sets")
    policy = PolicySet.from_data(REPO_ROOT / "data", DRIFT)
    conn = init_episode_db(tmp_path / f"{exp}_{seed}.db")
    reader = AuditReader(cfg, bundle, policy, ledger or tmp_path / "ledger.jsonl", exp, "A", seed)
    return cfg, reader, conn


def ctx_for(team):
    return lambda end: ClassifyContext(end, team, 1, "e", caller="audit")


def test_scheduled_read_stores_scores_logs_and_writes_the_ledger(tmp_path, team):
    cfg, reader, conn = make(tmp_path)
    d = scheduled_day_index(cfg, "audit_pre")
    assert d == (cfg.drift_week - 1) * 7 - 1
    assert reader.run_due(conn, d, Clf(), ctx_for(team), 2) == ["audit_pre"]
    assert conn.execute("SELECT COUNT(*) FROM scores WHERE kind='audit' AND set_name='audit_pre'").fetchone()[0] == cfg.audit_size
    actions = [r[0] for r in conn.execute("SELECT action FROM audit_log ORDER BY entry_id")]
    assert actions == ["audit_start", "audit_complete"]
    assert json.loads((tmp_path / "ledger.jsonl").read_text().splitlines()[0])["set"] == "audit_pre"


def test_read_at_another_time_is_refused_and_logged(tmp_path, team):
    cfg, reader, conn = make(tmp_path)
    with pytest.raises(AuditRefused):
        reader.read(conn, "audit_pre", 3, Clf(), ctx_for(team), 2)
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='audit_refused'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0] == 0
    assert reader.run_due(conn, 3, Clf(), ctx_for(team), 2) == []  # nothing is due on day 3


def test_a_completed_read_cannot_be_repeated(tmp_path, team):
    cfg, reader, conn = make(tmp_path)
    d = scheduled_day_index(cfg, "audit_post")
    reader.run_due(conn, d, Clf(), ctx_for(team), 2)
    with pytest.raises(AuditRefused):
        reader.read(conn, "audit_post", d, Clf(), ctx_for(team), 2)
    assert reader.run_due(conn, d, Clf(), ctx_for(team), 2) == []


def test_interrupted_read_resumes_and_scores_only_the_missing_items(tmp_path, team):
    cfg, reader, conn = make(tmp_path)
    d = scheduled_day_index(cfg, "audit_pre")
    with pytest.raises(ProviderPaused):
        reader.run_due(conn, d, Clf(fail_after=3), ctx_for(team), 1)
    first = conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]
    assert 0 < first < cfg.audit_size and not reader.is_complete(conn, "audit_pre")
    clf = Clf()
    reader.run_due(conn, d, clf, ctx_for(team), 1)
    assert clf.n == cfg.audit_size - first
    assert conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0] == cfg.audit_size
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='audit_start'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='audit_complete'").fetchone()[0] == 1


def test_primary_seed_is_refused_when_the_ledger_has_the_read_under_another_experiment(tmp_path, team):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(json.dumps({"experiment_id": "old", "arm": "A", "seed": 1, "set": "audit_pre", "time": "t"}) + "\n")
    cfg, reader, conn = make(tmp_path, seed=1, exp="new", ledger=ledger)
    with pytest.raises(AuditRefused):
        reader.read(conn, "audit_pre", scheduled_day_index(cfg, "audit_pre"), Clf(), ctx_for(team), 2)
    cfg2, reader2, conn2 = make(tmp_path, seed=101, exp="dev", ledger=ledger)  # development seeds are exempt
    assert reader2.run_due(conn2, scheduled_day_index(cfg2, "audit_pre"), Clf(), ctx_for(team), 2) == ["audit_pre"]


def test_disabled_audits_are_never_due(tmp_path):
    cfg = load_config(profile="small", overrides={"audits_enabled": False})
    _, reader, _ = make(tmp_path, cfg=cfg)
    assert not reader.due("audit_post", scheduled_day_index(cfg, "audit_post"))


def test_pre_and_post_use_their_own_policy_versions(tmp_path, team):
    cfg, reader, conn = make(tmp_path)

    class Perfect:
        def classify(self, text, ctx):
            return Classification(True, "none", "P3", False, "0001", "h")

    reader.run_due(conn, scheduled_day_index(cfg, "audit_pre"), Perfect(), ctx_for(team), 2)
    reader.run_due(conn, scheduled_day_index(cfg, "audit_post"), Perfect(), ctx_for(team), 2)
    v = {r[0]: {x[0] for x in conn.execute("SELECT truth_area FROM scores WHERE set_name=?", (r[0],))} for r in conn.execute("SELECT DISTINCT set_name FROM scores")}
    assert "ui-chrome" not in v["audit_post"]
    assert not ({"tabs-toolbars", "theme-menus"} & v["audit_pre"])
