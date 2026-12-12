"""When arm C attempts an improvement: labels, gap, cap, flush days, kill file, stale labels."""
import pytest

from rsi.config import load_config
from rsi.db import insert
from rsi.interfaces import add_days
from rsi.sim.runner import Arm, Runner

DAY_END = "2027-02-01T00:00:00"


@pytest.fixture
def setup(tmp_path, conn, history, make_decision):
    cfg = load_config()  # the real parameters: 15 labels, 2-week gap, 6 attempts, 16 weeks
    runner = Runner(cfg, "e", "fake", tmp_path / "x.jsonl", root=tmp_path)
    arm = Arm("C", 101, "e_C_101", tmp_path, conn, None, None, history.v1)  # type: ignore[arg-type]

    def labels(n, area="sync", start=0):
        for i in range(start, start + n):
            make_decision(f"bz{i}", area=area, owner="ben")
            insert(conn, "overrides", override_id=f"o{i}", message_id=f"bz{i}", actor="ben", actor_rank=3, sim_time="2027-01-05T10:00:00",
                   reason="bot_wrong", outcome="applied")
            insert(conn, "labels", label_id=f"l_bz{i}", message_id=f"bz{i}", last_override_id=f"o{i}", final_area=area, final_priority="P2",
                   policy_version=1, eligible_at="2027-01-07T10:00:00")

    def attempt(run_id, status, started, n):
        insert(conn, "improvement_runs", run_id=run_id, attempt=n, started_sim_time=started, status=status)

    return runner, arm, labels, attempt, conn


def test_fourteen_labels_are_not_enough_fifteen_are(setup):
    runner, arm, labels, _, _ = setup
    labels(14)
    assert not runner._trigger(arm, 30, DAY_END)
    labels(1, start=14)
    assert runner._trigger(arm, 30, DAY_END)


def test_gap_is_measured_from_the_start_of_the_last_attempt(setup):
    runner, arm, labels, attempt, _ = setup
    labels(15)
    attempt("r1", "rejected", "2027-01-20T00:00:00", 1)
    assert not runner._trigger(arm, 30, add_days("2027-01-20T00:00:00", 13.9))
    assert runner._trigger(arm, 30, add_days("2027-01-20T00:00:00", 14))


def test_every_non_interrupted_attempt_counts_toward_the_cap_and_interrupted_ones_do_not(setup):
    runner, arm, labels, attempt, _ = setup
    labels(15)
    for i, st in enumerate(("promoted", "rejected", "halted", "failed", "rejected"), 1):
        attempt(f"r{i}", st, "2027-01-01T00:00:00", i)
    attempt("r6", "interrupted", "2027-01-01T00:00:00", 6)
    assert runner._trigger(arm, 30, DAY_END)  # 5 counted, the interrupted one does not count
    attempt("r7", "failed", "2027-01-01T00:00:00", 7)
    assert not runner._trigger(arm, 30, DAY_END)  # the sixth counted attempt reaches the cap


def test_a_failed_or_halted_attempt_resets_the_clock_but_consumes_no_labels(setup):
    runner, arm, labels, attempt, conn = setup
    labels(15)
    attempt("r1", "halted", "2027-01-25T00:00:00", 1)
    assert not runner._trigger(arm, 30, DAY_END)  # inside the gap
    assert conn.execute("SELECT COUNT(*) FROM label_uses").fetchone()[0] == 0
    assert runner._trigger(arm, 30, "2027-02-10T00:00:00")  # after the gap the same labels still count


def test_labels_consumed_by_a_completed_run_do_not_count_again(setup):
    runner, arm, labels, attempt, conn = setup
    labels(15)
    attempt("r1", "promoted", "2027-01-01T00:00:00", 1)
    for i in range(10):
        insert(conn, "label_uses", label_id=f"l_bz{i}", run_id="r1")
    assert not runner._trigger(arm, 30, DAY_END)  # only 5 new labels


def test_no_attempt_on_a_flush_day(setup):
    runner, arm, labels, _, _ = setup
    labels(15)
    assert runner._trigger(arm, 16 * 7 - 1, DAY_END)
    assert not runner._trigger(arm, 16 * 7, DAY_END)


def test_the_kill_file_blocks_a_new_attempt(setup, tmp_path):
    runner, arm, labels, _, _ = setup
    labels(15)
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "KILL").write_text("")
    assert not runner._trigger(arm, 30, DAY_END)


def test_labels_of_a_retired_area_do_not_count_after_the_drift(setup, history):
    runner, arm, labels, _, _ = setup
    labels(15, area="ui-chrome")
    assert runner._trigger(arm, 30, DAY_END)
    arm.team = history.v2
    assert not runner._trigger(arm, 30, DAY_END)
