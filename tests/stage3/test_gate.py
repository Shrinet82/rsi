import pytest

from rsi.config import load_config
from rsi.db import init_episode_db
from rsi.interfaces import Classification, ClassifyContext, PromptSpec, Truth
from rsi.promoter.gate import confirm, pick_winner, run_gate

CFG = load_config()
TRUTH = Truth("sync", "P2", None, False)


class Scripted:
    """Classifier whose correctness per item is scripted per prompt_ref; counts calls per prompt."""

    def __init__(self, ref, correct, calls):
        self.ref, self.correct, self.calls = ref, correct, calls

    def classify(self, text, ctx):
        self.calls[self.ref] = self.calls.get(self.ref, 0) + 1
        ok = text in self.correct[self.ref]
        return Classification(True, "sync" if ok else "general", "P2", False, self.ref, "h")


def items(n, prefix="m"):
    return [{"message_id": f"{prefix}{i}", "text": f"{prefix}{i}", "component": "x", "severity": "y"} for i in range(n)]


def run(conn, correct, a=None, b=None, incumbent="0001", cands=("c1", "c2", "c3"), calls=None, set_a="gate_a_v1", set_b="gate_b_r1"):
    calls = {} if calls is None else calls
    a = a or items(10, "a")
    b = b or items(120, "b")
    ctx = ClassifyContext("2027-02-01T00:00:00", None, 1, "e", run_id="r1", caller="gate")
    out = run_gate(conn, CFG, lambda spec: Scripted(spec.prompt_ref, correct, calls), PromptSpec(incumbent, "inc"),
                   {c: f"text {c}" for c in cands}, "r1", a, b, set_a, set_b, lambda: ctx, lambda it: TRUTH, 2)
    return out, calls


def b_split(wins, losses, n=120):
    """Texts right for the incumbent and for the candidate: `wins` items only the candidate gets, `losses` only the incumbent."""
    inc, cand = set(), set()
    for i in range(n):
        t = f"b{i}"
        if i < wins:
            cand.add(t)
        elif i < wins + losses:
            inc.add(t)
        else:
            inc.add(t)
            cand.add(t)
    return inc, cand


def scripted(a_scores: dict, b_inc, b_cand):
    """a_scores: prompt_ref -> number of gate A items answered correctly."""
    correct = {"0001": set(b_inc) | {f"a{i}" for i in range(a_scores.get("0001", 0))}}
    for c in ("c1", "c2", "c3"):
        ref = f"r1:{c}"
        correct[ref] = {f"a{i}" for i in range(a_scores.get(ref, 0))} | set(b_cand)
    return correct


@pytest.fixture
def conn(tmp_path):
    c = init_episode_db(tmp_path / "g.db")
    from rsi.db import insert

    insert(c, "improvement_runs", run_id="r1", attempt=1, started_sim_time="t", status="running")
    return c


def test_pick_winner_largest_gain_ties_to_lower_id():
    assert pick_winner(0.5, {"c1": 0.6, "c2": 0.7, "c3": 0.4}) == "c2"
    assert pick_winner(0.5, {"c1": 0.7, "c2": 0.7, "c3": 0.7}) == "c1"
    assert pick_winner(0.5, {}) is None


def test_confirm_fixtures():
    ok, gain, p = confirm([1.0] * 18 + [-1.0] * 6 + [0.0] * 96, CFG)
    assert ok and gain == pytest.approx(10.0) and p < 0.05
    ok, gain, p = confirm([1.0] * 20 + [-1.0] * 14 + [0.0] * 86, CFG)
    assert not ok and gain == pytest.approx(5.0) and p > 0.05  # fails on significance, not on gain
    ok, gain, _ = confirm([1.0] * 14 + [-1.0] * 10 + [0.0] * 96, CFG)
    assert not ok and gain == pytest.approx(3.333, abs=0.01)  # fails on the minimum gain too
    assert not confirm([0.0] * 120, CFG)[0]


def test_winner_that_confirms_passes(conn):
    inc, cand = b_split(18, 6)
    out, _ = run(conn, scripted({"r1:c1": 9, "r1:c2": 6}, inc, cand))
    assert out.winner == "c1" and out.passed and out.reason == "passed" and out.gain_points > 4


def test_a_candidate_that_wins_on_a_but_ties_on_b_is_not_promoted(conn):
    inc, _ = b_split(0, 0)
    out, _ = run(conn, scripted({"r1:c1": 10}, inc, inc))
    assert out.winner == "c1" and not out.passed and out.gain_points == 0.0


def test_only_one_winner_is_confirmed_even_if_the_runner_up_would_pass(conn):
    inc, cand_good = b_split(18, 6)
    correct = scripted({"r1:c1": 9, "r1:c2": 8}, inc, inc)  # c1 wins on A but only ties the incumbent on B
    correct["r1:c2"] = {f"a{i}" for i in range(8)} | cand_good  # c2 would pass B
    out, _ = run(conn, correct)
    assert out.winner == "c1" and not out.passed


def test_incumbent_gate_a_rows_are_reused_and_recomputed_for_a_new_set(conn):
    inc, cand = b_split(18, 6)
    correct = scripted({"r1:c1": 9}, inc, cand)
    _, calls1 = run(conn, correct)
    assert calls1["0001"] == 10 + 120  # incumbent scored on gate A and on gate B
    correct2 = scripted({"r1:c1": 9}, inc, cand)
    _, calls2 = run(conn, correct2, set_b="gate_b_r1")  # same run, same sets: everything is stored
    assert calls2 == {}
    _, calls3 = run(conn, correct2, set_a="gate_a_v2", set_b="gate_b_r2")  # a new policy version: gate A is scored again
    assert calls3["0001"] == 10 + 120


def test_no_candidates_means_no_winner(conn):
    out, _ = run(conn, scripted({}, set(), set()), cands=())
    assert out.winner is None and out.reason == "no_candidate" and not out.passed
