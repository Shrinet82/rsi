import pytest

from rsi.interfaces import OverrideEvent
from rsi.ownership import authority
from rsi.ownership.authority import decide, resolve, submit_override, sweep

T0 = "2027-01-05T10:00:00"


def ov(mid, actor, t, **kw):
    return OverrideEvent(message_id=mid, actor=actor, sim_time=t, **kw)


def submit(conn, team, ev):
    return submit_override(conn, ev, team, window_hours=24, limit=2)


def asg(conn, mid):
    return dict(conn.execute("SELECT * FROM assignments WHERE message_id=?", (mid,)).fetchone())


def test_decide_table():
    assert decide("x", None, "bot", 0, 0, 2) == "rejected"
    assert decide("fay", 1, "ben", 3, 0, 2) == "contested"
    assert decide("ben", 3, "fay", 1, 0, 2) == "applied"
    assert decide("fay", 1, "bot", 0, 0, 2) == "applied"
    assert decide("chi", 3, "ben", 3, 0, 2) == "applied"
    assert decide("chi", 3, "ben", 3, 2, 2) == "contested"
    assert decide("ben", 3, "ben", 3, 5, 2) == "applied"


def test_senior_over_junior_applied_and_becomes_setter(conn, team, make_decision):
    mid = make_decision(area="sync", owner="ben")
    assert submit(conn, team, ov(mid, "fay", T0, new_area="general")) == "applied"
    assert submit(conn, team, ov(mid, "ben", "2027-01-05T12:00:00", new_priority="P1")) == "applied"
    a = asg(conn, mid)
    assert (a["set_by_actor"], a["set_by_rank"], a["priority"], a["area"]) == ("ben", 3, "P1", "general")


def test_junior_over_senior_contested_and_not_applied(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ben", T0, new_priority="P1"))
    assert submit(conn, team, ov(mid, "fay", "2027-01-05T11:00:00", new_priority="P3")) == "contested"
    assert asg(conn, mid)["priority"] == "P1"


def test_rank_one_overrides_bot(conn, team, make_decision):
    mid = make_decision()
    assert submit(conn, team, ov(mid, "fay", T0, new_priority="P3")) == "applied"
    assert asg(conn, mid)["set_by_rank"] == 1


def test_not_in_roster_rejected(conn, team, make_decision):
    mid = make_decision()
    assert submit(conn, team, ov(mid, "mallory", T0, new_priority="P3")) == "rejected"
    assert asg(conn, mid)["priority"] == "P2"


def test_peer_third_change_is_contested(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ben", "2027-01-05T09:00:00", new_priority="P1"))
    submit(conn, team, ov(mid, "chi", "2027-01-05T10:00:00", new_priority="P2"))
    assert submit(conn, team, ov(mid, "ben", "2027-01-05T11:00:00", new_priority="P1")) == "contested"
    assert asg(conn, mid)["priority"] == "P2"


def test_setter_changes_own_value_applied(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ben", T0, new_priority="P1"))
    assert submit(conn, team, ov(mid, "ben", "2027-01-06T10:00:00", new_priority="P3")) == "applied"


def test_contested_resolved_applied_by_higher_rank(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "dev", T0, new_priority="P1"))
    assert submit(conn, team, ov(mid, "fay", "2027-01-05T12:00:00", new_priority="P3")) == "contested"
    oid = conn.execute("SELECT override_id FROM overrides WHERE outcome='contested'").fetchone()[0]
    assert not resolve(conn, oid, "fay", "applied", "2027-01-06T10:00:00", team)  # a junior cannot resolve
    assert resolve(conn, oid, "ben", "applied", "2027-01-06T10:00:00", team)
    a = asg(conn, mid)
    assert (a["priority"], a["set_by_actor"], a["set_by_rank"]) == ("P3", "fay", 1)
    assert not resolve(conn, oid, "ben", "applied", "2027-01-06T11:00:00", team)  # already resolved


def test_contest_against_rank_four_only_resolved_by_setter(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ana", T0, new_priority="P1"))
    assert submit(conn, team, ov(mid, "ben", "2027-01-05T11:00:00", new_priority="P3")) == "contested"
    oid = conn.execute("SELECT override_id FROM overrides WHERE outcome='contested'").fetchone()[0]
    assert not resolve(conn, oid, "ben", "applied", "2027-01-06T10:00:00", team)
    assert resolve(conn, oid, "ana", "applied", "2027-01-06T10:00:00", team)
    assert asg(conn, mid)["priority"] == "P3"


def test_contest_expires_after_seven_days_and_sweep_is_idempotent(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ana", T0, new_priority="P1"))
    submit(conn, team, ov(mid, "ben", "2027-01-05T11:00:00", new_priority="P3"))
    assert sweep(conn, "2027-01-10T00:00:00", 7) == 0
    assert sweep(conn, "2027-01-13T00:00:00", 7) == 1
    assert sweep(conn, "2027-01-20T00:00:00", 7) == 0
    assert conn.execute("SELECT resolution FROM override_resolutions").fetchone()[0] == "expired"
    assert asg(conn, mid)["priority"] == "P1"


def test_denied_leaves_assignment(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "dev", T0, new_priority="P1"))
    submit(conn, team, ov(mid, "fay", "2027-01-05T12:00:00", new_priority="P3"))
    oid = conn.execute("SELECT override_id FROM overrides WHERE outcome='contested'").fetchone()[0]
    assert resolve(conn, oid, "dev", "denied", "2027-01-06T10:00:00", team)
    assert asg(conn, mid)["priority"] == "P1"


def test_area_only_override_sets_that_areas_owner(conn, team, make_decision):
    mid = make_decision(area="sync", owner="ben")
    submit(conn, team, ov(mid, "ben", T0, new_area="general"))
    a = asg(conn, mid)
    assert (a["area"], a["owner"]) == ("general", "ana")


def test_area_that_no_longer_exists_gives_null_owner(conn, history, make_decision):
    mid = make_decision()
    team_v2 = history.v2
    submit(conn, team_v2, ov(mid, "ben", "2027-03-01T10:00:00", new_area="ui-chrome"))
    assert asg(conn, mid)["owner"] is None


def test_stacked_overrides_keep_both_fields(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ben", T0, new_area="general"))
    submit(conn, team, ov(mid, "ben", "2027-01-05T11:00:00", new_priority="P1"))
    a = asg(conn, mid)
    assert (a["area"], a["priority"]) == ("general", "P1")


def test_owner_only_override_keeps_area_and_priority(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "ben", T0, new_owner="chi"))
    a = asg(conn, mid)
    assert (a["owner"], a["area"], a["priority"]) == ("chi", "sync", "P2")


def test_effective_time(conn, team, make_decision):
    mid = make_decision()
    submit(conn, team, ov(mid, "dev", T0, new_priority="P1"))
    submit(conn, team, ov(mid, "fay", "2027-01-05T12:00:00", new_priority="P3"))
    rows = conn.execute("SELECT * FROM overrides ORDER BY sim_time").fetchall()
    assert authority.effective_time(conn, rows[0]) == T0
    assert authority.effective_time(conn, rows[1]) is None
    resolve(conn, rows[1]["override_id"], "ben", "applied", "2027-01-06T09:00:00", team)
    assert authority.effective_time(conn, rows[1]) == "2027-01-06T09:00:00"


@pytest.mark.parametrize("bad", ["x"])
def test_unknown_message_raises(conn, team, bad):
    with pytest.raises(KeyError):
        submit(conn, team, ov(bad, "ben", T0, new_priority="P1"))
