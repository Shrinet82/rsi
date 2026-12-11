import collections

from rsi.config import load_config
from rsi.interfaces import Truth
from rsi.sim.human import Human


def make(history, seed=1, **ov):
    return Human(load_config(overrides=ov), history, seed)


TRUTH = Truth("sync", "P1", "ben", False)


def wrong_plan(h, i, **kw):
    return h.plan_events(f"bz{i}", "2027-01-05T10:00:00", True, "general", "P3", TRUTH, "2027-01-05T10:00:00", **kw) if False else \
        h.plan_events(f"bz{i}", "2027-01-05T10:00:00", True, "general", "P3", TRUTH, "2027-01-05T10:00:00")


def test_same_message_same_draws_regardless_of_order(history):
    a, b = make(history), make(history)
    ids = [f"bz{i}" for i in range(50)]
    r1 = {i: wrong_plan(a, int(i[2:])) for i in ids}
    r2 = {i: wrong_plan(b, int(i[2:])) for i in reversed(ids)}
    assert r1 == r2


def test_corrected_share_and_actor_mix_and_delay(history):
    h = make(history)
    n = 10000
    plans = [wrong_plan(h, i) for i in range(n)]
    first = [p[0] for p in plans if p]
    assert abs(len(first) / n - 0.70) < 0.02
    mix = collections.Counter(("owner" if e.event.actor == "ben" else "junior" if e.event.actor == "fay" else "other") for e in first)
    tot = sum(mix.values())
    assert abs(mix["owner"] / tot - 0.60) < 0.02
    assert abs(mix["other"] / tot - 0.30) < 0.02
    assert abs(mix["junior"] / tot - 0.10) < 0.02
    for e in first[:200]:
        hours = (int(e.time[8:10]) - 5) * 24 + int(e.time[11:13]) - 10 + (int(e.time[14:16])) / 60
        assert 1 - 0.02 <= hours <= 48 + 0.02
        assert e.event.reason == "bot_wrong" and e.event.new_area == "sync" and e.event.new_priority == "P1"


def test_second_overrides_follow_p_second_with_days_delay(history):
    h = make(history)
    plans = [wrong_plan(h, i) for i in range(6000)]
    firsts = [p for p in plans if p]
    seconds = [p for p in firsts if len(p) == 2]
    assert abs(len(seconds) / len(firsts) - 0.10) < 0.02
    for p in seconds[:50]:
        assert p[1].event.reason == "context_changed" and p[1].event.actor != p[0].event.actor
        assert p[1].time > p[0].time


def test_reassignment_never_targets_the_true_owners_area_and_is_tagged(history):
    h = make(history)
    right = Truth("sync", "P2", "ben", False)
    evs = []
    for i in range(4000):
        p = h.plan_events(f"bz{i}", "2027-01-05T10:00:00", False, "sync", "P2", right, "2027-01-05T10:00:00")
        evs += [e.event for e in p]
    assert abs(len(evs) / 4000 - 0.15) < 0.02
    assert all(e.new_area != "sync" and e.actor != "ben" for e in evs)
    reasons = collections.Counter(e.reason for e in evs)
    assert abs(reasons["bot_wrong"] / len(evs) - 0.10) < 0.03
    assert set(reasons) <= {"bot_wrong", "load", "person_unavailable"}


def test_event_ids_follow_plan_order_and_chatter_is_ignored(history):
    h = make(history, p_second=1.0, p_correct=1.0)
    p = wrong_plan(h, 7)
    assert [e.event.override_id for e in p] == ["o_bz7_1", "o_bz7_2"]
    assert h.plan_events("ch_1_1", "2027-01-05T10:00:00", True, None, None, Truth(None, None, None, True), "2027-01-05T10:00:00") == []


def test_confirm_plan_depends_on_setter_rank(history):
    h = make(history, p_confirm=1.0)
    e = h.plan_confirm("o_x_2", "x", "2027-01-05T10:00:00", "ana", 4)
    assert e.event.actor == "ana" and e.event.override_id == "o_x_2" and e.event.reason == "confirm"
    e = h.plan_confirm("o_x_2", "x", "2027-01-05T10:00:00", "dev", 2)
    assert history.v1.people[e.event.actor].rank > 2
    none = make(history, p_confirm=0.0).plan_confirm("o_x_2", "x", "2027-01-05T10:00:00", "dev", 2)
    assert none is None


def test_same_seed_identical_events(history):
    assert wrong_plan(make(history, seed=5), 3) == wrong_plan(make(history, seed=5), 3)
