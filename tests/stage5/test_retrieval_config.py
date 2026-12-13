import random

from rsi.arms import retrieval_config as rc
from rsi.arms.few_shot import Retriever
from rsi.interfaces import ClassifyContext


def lab(i, text, area="sync", t="2027-01-10T00:00:00"):
    return {"label_id": f"l{i:03d}", "text": text, "final_area": area, "final_priority": "P2", "eligible_at": t}


def ctx(labels, now="2027-03-01T00:00:00"):
    return ClassifyContext(now, None, 1, "ep", labels_view=lambda: labels)


LABELS = [lab(1, "tab crashes when closing window", "tabs"), lab(2, "tab bar crash on close", "tabs"),
          lab(3, "sync fails with password error", "sync"), lab(4, "bookmarks sync broken", "sync"),
          lab(5, "crash when closing many tabs quickly", "tabs"), lab(6, "theme menu colours wrong", "theme")]


def test_clamp_fills_missing_keys_from_arm_b_and_clamps_every_bound():
    assert rc.clamp({}) == rc.ARM_B
    c = rc.clamp({"k": 99, "example_chars": 5, "min_similarity": 2, "recency_half_life_days": 3, "max_per_area": -1,
                  "order": "random", "extra": 1})
    assert (c.k, c.example_chars, c.min_similarity, c.recency_half_life_days, c.max_per_area, c.order) == (16, 100, 0.5, 7, 0, "similar_first")
    assert rc.clamp({"k": "x", "recency_half_life_days": 500}).k == 8 and rc.clamp({"recency_half_life_days": 500}).recency_half_life_days == 120
    assert rc.clamp({"recency_half_life_days": 0}).recency_half_life_days == 0


def test_fill_drops_the_incumbent_tried_and_repeated_settings_and_tops_up_deterministically():
    inc = rc.ARM_B
    tried = {rc.clamp({"k": 4}).key()}
    got = rc.fill([inc, rc.clamp({"k": 4}), rc.clamp({"k": 12}), rc.clamp({"k": 12})], inc, tried, 3, random.Random(1))
    assert len(got) == 3 and got[0].k == 12
    keys = [g.key() for g in got]
    assert len(set(keys)) == 3 and inc.key() not in keys and rc.clamp({"k": 4}).key() not in keys
    assert keys == [g.key() for g in rc.fill([inc, rc.clamp({"k": 12})], inc, tried, 3, random.Random(1))]


def test_arm_b_settings_retrieve_exactly_what_arm_b_retrieves():
    for text in ("tab crash on close", "sync password", "colours of the menu", "nothing in common"):
        assert rc.ConfigRetriever(rc.ARM_B)(text, ctx(LABELS)) == Retriever(8)(text, ctx(LABELS))


def test_k_floor_area_cap_and_order():
    q = "tab crash closing"
    assert rc.ConfigRetriever(rc.clamp({"k": 0}))(q, ctx(LABELS)) == []
    assert len(rc.ConfigRetriever(rc.clamp({"k": 2}))(q, ctx(LABELS))) == 2
    floor = rc.ConfigRetriever(rc.clamp({"min_similarity": 0.2}))(q, ctx(LABELS))
    assert floor and all(x["final_area"] == "tabs" for x in floor)
    capped = rc.ConfigRetriever(rc.clamp({"max_per_area": 1}))(q, ctx(LABELS))
    assert len({x["final_area"] for x in capped}) == len(capped)
    first = rc.ConfigRetriever(rc.ARM_B)(q, ctx(LABELS))
    assert rc.ConfigRetriever(rc.clamp({"order": "similar_last"}))(q, ctx(LABELS)) == first[::-1]


def test_recency_prefers_the_newer_of_two_equally_similar_labels_and_never_returns_the_message_itself():
    old, new = lab(1, "crash on close", "tabs", "2027-01-01T00:00:00"), lab(2, "crash on close", "sync", "2027-02-25T00:00:00")
    labels = [old, new, lab(3, "the query itself")]
    assert rc.ConfigRetriever(rc.clamp({"k": 1}))("crash on close now", ctx(labels))[0]["label_id"] == "l001"  # ties by id without recency
    assert rc.ConfigRetriever(rc.clamp({"k": 1, "recency_half_life_days": 14}))("crash on close now", ctx(labels))[0]["label_id"] == "l002"
    assert all(x["text"] != "the query itself" for x in rc.ConfigRetriever(rc.ARM_B)("the query itself", ctx(labels)))
