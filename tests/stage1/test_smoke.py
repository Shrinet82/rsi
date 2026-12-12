import sqlite3

from rsi.config import REPO_ROOT
from rsi.sim.runner import main


def test_stage1_smoke_command_writes_decision_override_and_label(tmp_path, monkeypatch):
    import rsi.sim.runner as r

    monkeypatch.setattr(r, "REPO_ROOT", tmp_path)
    for sub in ("data", "prompts"):
        (tmp_path / sub).mkdir()
    for p in ("data/team_v1.yaml", "data/team_v2.yaml", "data/policy_v1.yaml", "data/policy_v2.yaml", "data/chatter.txt", "prompts/baseline.md"):
        (tmp_path / p).write_bytes((REPO_ROOT / p).read_bytes())
    # the Runner takes its repo root from a default argument bound at import time, so run through the class too
    from rsi.config import load_config
    from rsi.sim.runner import Runner

    runner = Runner(load_config(profile="small"), "smoke", "fake", REPO_ROOT / "tests/fixtures/tickets_small.jsonl", root=tmp_path)
    assert runner.run_seed(101, ["A"])["status"] == "done"
    c = sqlite3.connect(tmp_path / "runs" / "smoke" / "A_101" / "rsi.db")
    for table in ("decisions", "overrides", "labels"):
        assert c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] >= 1, table
    assert main is not None


def test_unsupported_arm_is_refused():
    assert main(["--arms", "X", "--profile", "small", "--provider", "fake"]) == 2


def test_config_precedence_and_errors():
    import pytest

    from rsi.config import ConfigError, load_config

    base = load_config()
    assert base.weeks == 16 and base.tickets_per_week == 30
    small = load_config(profile="small")
    assert small.weeks == 4 and small.gate_b_size == 12
    cli = load_config(profile="small", weeks=6, overrides=["weeks=9", "p_correct=0.5"])
    assert cli.weeks == 9 and cli.p_correct == 0.5  # --set wins over --weeks, which wins over the profile
    assert load_config(overrides=["dev_seeds=[7, 8]"]).dev_seeds == [7, 8]
    with pytest.raises(ConfigError):
        load_config(overrides=["nonsense=1"])
    with pytest.raises(ConfigError):
        load_config(profile="huge")
    with pytest.raises(ConfigError):
        load_config(overrides=["no_equals_sign"])
    with pytest.raises(AttributeError):
        base.weeks = 3  # type: ignore[misc]
