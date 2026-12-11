from rsi.interfaces import OverrideEvent
from rsi.ownership.authority import resolve, submit_override
from rsi.ownership.labels import current_labels, derive_labels


def sub(conn, team, mid, actor, t, reason="bot_wrong", **kw):
    return submit_override(conn, OverrideEvent(message_id=mid, actor=actor, sim_time=t, reason=reason, **kw), team, 24, 2)


def derive(conn, history, now):
    return derive_labels(conn, history, now, 48)


def test_owner_correction_after_settle_makes_label(conn, history, team, make_decision):
    mid = make_decision(area="general", owner="ana", priority="P3")
    sub(conn, team, mid, "ben", "2027-01-05T10:00:00", new_area="sync")  # ben owns sync (the corrected area)
    assert derive(conn, history, "2027-01-06T10:00:00") == []  # not settled yet
    assert derive(conn, history, "2027-01-07T10:00:00") == [f"l_{mid}"]
    row = conn.execute("SELECT * FROM labels").fetchone()
    assert (row["final_area"], row["final_priority"], row["policy_version"]) == ("sync", "P3", 1)


def test_non_bot_wrong_reasons_give_no_label(conn, history, team, make_decision):
    mid = make_decision()
    sub(conn, team, mid, "ben", "2027-01-05T10:00:00", reason="load", new_area="general")
    assert derive(conn, history, "2027-02-01T00:00:00") == []


def test_contested_or_rejected_give_no_label(conn, history, team, make_decision):
    mid = make_decision()
    sub(conn, team, mid, "ana", "2027-01-05T09:00:00", new_priority="P1", reason="context_changed")
    sub(conn, team, mid, "ben", "2027-01-05T10:00:00", new_priority="P3")  # contested against rank 4
    sub(conn, team, "bz1", "mallory", "2027-01-05T11:00:00", new_priority="P3")  # rejected
    assert derive(conn, history, "2027-02-01T00:00:00") == []


def test_second_change_restarts_the_settle_clock(conn, history, team, make_decision):
    mid = make_decision()
    sub(conn, team, mid, "ben", "2027-01-05T10:00:00", new_priority="P1")
    sub(conn, team, mid, "ben", "2027-01-06T16:00:00", new_priority="P3")  # hour 30
    assert derive(conn, history, "2027-01-07T12:00:00") == []
    assert derive(conn, history, "2027-01-08T16:00:00") == [f"l_{mid}"]


def test_resolved_contest_measured_from_resolution(conn, history, team, make_decision):
    mid = make_decision()
    sub(conn, team, mid, "dev", "2027-01-05T10:00:00", new_priority="P1", reason="context_changed")
    sub(conn, team, mid, "fay", "2027-01-05T12:00:00", new_priority="P3")
    oid = conn.execute("SELECT override_id FROM overrides WHERE outcome='contested'").fetchone()[0]
    resolve(conn, oid, "ben", "applied", "2027-01-10T00:00:00", team)
    assert derive(conn, history, "2027-01-11T00:00:00") == []  # fay is neither owner nor rank 3
    assert conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0] == 0


def test_rank3_not_owner_gets_label_rank2_not_owner_does_not(conn, history, team, make_decision):
    a = make_decision("bz1", area="general", owner="ana")
    b = make_decision("bz2", area="general", owner="ana")
    sub(conn, team, a, "chi", "2027-01-05T10:00:00", new_priority="P1")  # chi rank 3, owns neither area
    sub(conn, team, b, "eve", "2027-01-05T10:00:00", new_priority="P1")  # eve rank 2, owns ui-chrome
    assert derive(conn, history, "2027-01-08T00:00:00") == ["l_bz1"]


def test_later_change_leaves_existing_label(conn, history, team, make_decision):
    mid = make_decision()
    sub(conn, team, mid, "ben", "2027-01-05T10:00:00", new_priority="P1")
    derive(conn, history, "2027-01-08T00:00:00")
    sub(conn, team, mid, "ben", "2027-01-09T10:00:00", new_priority="P3")
    assert derive(conn, history, "2027-02-01T00:00:00") == []
    assert conn.execute("SELECT final_priority FROM labels").fetchone()[0] == "P1"


def test_current_labels_drops_retired_areas_after_drift(conn, history, team, make_decision):
    a = make_decision("bz1", area="ui-chrome", owner="eve")
    b = make_decision("bz2", area="sync", owner="ben")
    sub(conn, team, a, "eve", "2027-01-05T10:00:00", new_priority="P1")
    sub(conn, team, b, "ben", "2027-01-05T10:00:00", new_priority="P1")
    derive(conn, history, "2027-01-10T00:00:00")
    assert {r["message_id"] for r in current_labels(conn, history.v1)} == {"bz1", "bz2"}
    assert {r["message_id"] for r in current_labels(conn, history.v2)} == {"bz2"}
