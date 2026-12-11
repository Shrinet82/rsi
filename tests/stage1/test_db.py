import sqlite3
import threading

import pytest

from rsi.db import APPEND_ONLY_CALLS, APPEND_ONLY_EPISODE, init_calls_db, insert


def seed_row(conn, table):
    """Insert one valid row into each append-only table, returning the key column and value for UPDATE tests."""
    insert(conn, "messages", message_id="m1", thread_id="m1", author="a", text="t", posted_at="2027-01-05T00:00:00")
    insert(conn, "decisions", decision_id="d_m1", message_id="m1", sim_time="t", prompt_ref="0001", prompt_hash="h", policy_version=1)
    insert(conn, "assignments", message_id="m1", set_by_actor="bot", set_by_rank=0, updated_at="t")
    insert(conn, "overrides", override_id="o1", message_id="m1", actor="ben", actor_rank=3, sim_time="t", reason="bot_wrong", outcome="applied")
    insert(conn, "override_resolutions", override_id="o1", sim_time="t", resolution="applied")
    insert(conn, "labels", label_id="l1", message_id="m1", last_override_id="o1", final_area="sync", final_priority="P2", policy_version=1, eligible_at="t")
    insert(conn, "improvement_runs", run_id="r1", attempt=1, started_sim_time="t", status="running")
    insert(conn, "label_uses", label_id="l1", run_id="r1")
    insert(conn, "promotions", promotion_id="p1", run_id="r1", from_bundle="0001", status="rejected", sim_time="t")
    insert(conn, "scores", kind="stream", set_name="stream", prompt_ref="0001", message_id="m1", policy_version=1, is_chatter=0, needs_human=0, sim_time="t")
    insert(conn, "audit_log", at="now", actor="x", action="y", detail="z")


@pytest.mark.parametrize("table", APPEND_ONLY_EPISODE)
def test_append_only_tables_reject_update_and_delete(conn, table):
    seed_row(conn, table)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(f"UPDATE {table} SET rowid=rowid")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(f"DELETE FROM {table}")


def test_mutable_tables_allow_update(conn):
    seed_row(conn, "x")
    conn.execute("UPDATE assignments SET area='sync'")
    conn.execute("UPDATE improvement_runs SET status='promoted'")
    insert(conn, "episodes", episode_id="e", experiment_id="x", arm="A", seed=1, status="running")
    conn.execute("UPDATE episodes SET status='done'")


def test_calls_table_is_append_only(tmp_path):
    c = init_calls_db(tmp_path / "calls.db")
    for t in APPEND_ONLY_CALLS:
        insert(c, t, call_id="c1", request_hash="h", caller="triage", model="m", provider_version="v", started_at="t", response="r", status="ok")
        with pytest.raises(sqlite3.DatabaseError):
            c.execute(f"DELETE FROM {t}")


def test_two_connections_in_two_threads(tmp_path):
    from rsi.db import connect, init_episode_db

    path = tmp_path / "t.db"
    init_episode_db(path).close()
    errors = []

    def writer(prefix):
        try:
            c = connect(path)
            for i in range(200):
                insert(c, "audit_log", at="now", actor=prefix, action="a", detail=str(i))
            c.close()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=writer, args=(p,)) for p in ("a", "b")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    c = connect(path)
    assert c.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 400


def test_second_decision_for_one_message_is_rejected(conn, make_decision):
    make_decision("bz1")
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, "decisions", decision_id="d2", message_id="bz1", sim_time="t", prompt_ref="0001", prompt_hash="h", policy_version=1)


def test_scores_unique_per_prompt_ref(conn):
    base = dict(kind="gate_a", set_name="gate_a_v1", message_id="m", policy_version=1, is_chatter=0, needs_human=0, sim_time="t")
    insert(conn, "scores", prompt_ref="0001", **base)
    insert(conn, "scores", prompt_ref="r1:c1", **base)
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, "scores", prompt_ref="0001", **base)


def test_pragmas(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
