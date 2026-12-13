import pytest

from rsi.brain import gate

AREAS = {1: "billing", 2: "frontend"}
NOW = "2027-06-01T00:00:00"
OLD = "2027-04-01T00:00:00"  # window closed
RECENT = "2027-05-25T00:00:00"  # inside the 14-day window


def rows(n, llm_priority_right, start=0, first_at=OLD, judged_in=None):
    """Half billing (truth P1), half frontend (truth P3), with separable text; the LLM gets the area right."""
    out = []
    for i in range(start, start + n):
        billing = i % 2 == 0
        truth = "P1" if billing else "P3"
        out.append({"ticket_id": i, "text": f"refund {i} card charged twice invoice" if billing else f"button {i} css misaligned page",
                    "area_id": 1 if billing else 2, "priority": truth, "llm_area_id": 1 if billing else 2,
                    "llm_priority": truth if llm_priority_right else "P2", "first_at": first_at, "judged_in": judged_in})
    return out


NEVER = {"tau_area": 1.01, "tau_priority": 1.01}


def test_not_ready_until_enough_fresh_rows_and_recent_reviews_do_not_count():
    r = gate.run(rows(99, False) + rows(50, False, start=200, first_at=RECENT), AREAS, NEVER, 1, NOW, resamples=500)
    assert r["status"] == "not_ready" and r["fresh"] == 99 and r["judge_ids"] == []


def test_the_judge_set_must_grow_past_everything_judged_before():
    judged = rows(150, False, judged_in=1)
    assert gate.run(judged + rows(120, False, start=500), AREAS, NEVER, 1, NOW, resamples=500)["status"] == "not_ready"
    assert gate.run(judged + rows(150, False, start=500), AREAS, NEVER, 1, NOW, resamples=500)["status"] != "not_ready"


def test_promotes_trusting_the_learner_when_the_llm_misses_priority_and_never_judges_rank_rows():
    r = gate.run(rows(200, False), AREAS, NEVER, 7, NOW, resamples=2000)
    assert r["status"] == "promoted" and r["gain_points"] >= 2 and r["p"] < 0.05
    assert r["candidate"]["tau_priority"] <= 1.0
    assert not set(r["rank_ids"]) & set(r["judge_ids"]) and len(r["judge_ids"]) == 120  # 40% of 200 moved to rank
    assert 0 < r["mde_points"] < 100


def test_no_candidate_when_the_llm_is_already_right_and_no_rows_are_used_up():
    r = gate.run(rows(200, True), AREAS, NEVER, 7, NOW, resamples=500)
    assert r["status"] == "no_candidate" and r["judge_ids"] == [] and r["candidate"] == NEVER


def test_rows_whose_llm_answer_is_missing_or_retired_are_not_eligible():
    rs = rows(120, False)
    for r in rs[:30]:
        r["llm_area_id"] = None
    assert gate.run(rs, AREAS, NEVER, 1, NOW, resamples=500)["fresh"] == 90


@pytest.mark.parametrize("d,n,want", [(0.1, 100, 7.87), (0.0, 400, 0.62)])
def test_mde(d, n, want):
    assert gate.mde_points(d, n) == pytest.approx(want, abs=0.02)
