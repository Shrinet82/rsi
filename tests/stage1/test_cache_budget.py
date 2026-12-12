import pytest

from rsi.config import load_config
from rsi.db import init_calls_db
from rsi.interfaces import BudgetExceeded, ModelRequest
from rsi.providers.budget import CallBudget
from rsi.providers.cache import CachedProvider
from rsi.providers.fake import FakeProvider


def oracle(text):
    return {"correct": (True, "sync", "P2"), "wrong": (True, "sync", "P2")}


class Counting(FakeProvider):
    def __init__(self, model="fake", cost=0.0):
        super().__init__(oracle, 1.0)
        self.n, self.model_name, self.cost = 0, model, cost

    def identity(self, request):
        return {**super().identity(request), "model": self.model_name}

    def complete(self, request):
        self.n += 1
        r = super().complete(request)
        r.cost_usd = self.cost
        return r


def req(text="a", repeat=0, ep="x_A_1", caller="triage", run=None):
    return ModelRequest(system="s", user=f'Message:\n"""\n{text}\n"""', json_schema=None, caller=caller, episode_id=ep, run_id=run, repeat_index=repeat)


@pytest.fixture
def make(tmp_path):
    def _make(cap_ab=900, cost_cap=25.0, inner=None, proposer_cap=8, db=None):
        budget = CallBudget(proposer_cap, lambda e: cap_ab, cost_cap)
        inner = inner or Counting()
        conn = init_calls_db(db or tmp_path / "calls.db")
        return CachedProvider(inner, conn, budget), inner, budget

    return _make


def test_same_request_twice_is_one_call_one_row(make):
    p, inner, _ = make()
    r1, r2 = p.complete(req()), p.complete(req())
    assert inner.n == 1 and not r1.from_cache and r2.from_cache
    assert p.requests["x_A_1"] == 2 and p.calls["x_A_1"] == 1
    assert p.conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 1


def test_different_repeat_index_is_a_new_call(make):
    p, inner, _ = make()
    p.complete(req(repeat=0))
    p.complete(req(repeat=1))
    assert inner.n == 2


def test_changed_model_name_misses(make, tmp_path):
    p1, i1, _ = make(inner=Counting("m1"), db=tmp_path / "shared.db")
    p1.complete(req())
    p2, i2, _ = make(inner=Counting("m2"), db=tmp_path / "shared.db")
    p2.complete(req())
    assert i2.n == 1


def test_cap_exceeded_makes_no_call(make):
    p, inner, _ = make(cap_ab=2)
    p.complete(req("a"))
    p.complete(req("b"))
    with pytest.raises(BudgetExceeded):
        p.complete(req("c"))
    assert inner.n == 2
    p.complete(req("a"))  # cache hits are never charged
    assert inner.n == 2


def test_cost_cap_stops_calls_and_cost_is_tracked(make):
    p, inner, budget = make(cost_cap=0.05, inner=Counting(cost=0.03))
    p.complete(req("a"))
    p.complete(req("b"))
    assert budget.cost == pytest.approx(0.06)
    with pytest.raises(BudgetExceeded) as e:
        p.complete(req("c"))
    assert e.value.caller == "cost" and inner.n == 2


def test_proposer_cap_per_run(make):
    p, _, _ = make(proposer_cap=2)
    p.complete(req("a", caller="proposer", run="r1"))
    p.complete(req("b", caller="proposer", run="r1"))
    with pytest.raises(BudgetExceeded):
        p.complete(req("c", caller="proposer", run="r1"))
    p.complete(req("c", caller="proposer", run="r2"))


def test_crash_and_rerun_only_makes_remaining_calls(make, tmp_path):
    db = tmp_path / "crash.db"
    p, i1, _ = make(db=db)
    for t in "abc":
        p.complete(req(t))
    p2, i2, _ = make(db=db)
    for t in "abcde":
        p2.complete(req(t))
    assert i1.n == 3 and i2.n == 2


def test_two_arms_of_one_seed_share_identical_requests(make, tmp_path):
    db = tmp_path / "seed.db"
    a, ia, _ = make(db=db)
    c, ic, _ = make(db=db)
    a.complete(req("same", ep="x_A_1"))
    c.complete(req("same", ep="x_C_1"))
    assert ia.n == 1 and ic.n == 0 and c.requests["x_C_1"] == 1 and c.calls["x_C_1"] == 0


def test_episode_cap_depends_on_arm():
    b = CallBudget.from_config(load_config())
    assert b.episode_cap("e_A_1") == 900 and b.episode_cap("e_B_1") == 900 and b.episode_cap("e_C_1") == 4500
