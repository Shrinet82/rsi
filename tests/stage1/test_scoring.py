import pytest

from rsi.interfaces import Classification, ClassifyContext, ScoringAborted, Truth
from rsi.sim.scoring import score_item, score_set


def cl(is_ticket=True, area="sync", priority="P2", nh=False, err=False):
    return Classification(is_ticket, area, priority, nh, "0001", "h", errored=err)


T = Truth("sync", "P2", "ben", False)


def row(c, truth=T):
    return score_item(truth, c, "stream", "stream", "0001", "m", 1, "t")


def test_joint_requires_both():
    assert row(cl()).joint_ok == 1
    r = row(cl(priority="P1"))
    assert (r.area_ok, r.priority_ok, r.joint_ok) == (1, 0, 0)


def test_needs_human_and_missed_ticket_count_wrong():
    assert row(cl(is_ticket=None, area=None, priority=None, nh=True, err=True)).joint_ok == 0
    assert row(cl(is_ticket=False, area="none", priority="P3")).joint_ok == 0


def test_chatter_false_positive():
    ch = Truth(None, None, None, True)
    assert row(cl(), ch).false_positive == 1
    assert row(cl(is_ticket=False, area="none", priority="P3"), ch).false_positive == 0
    assert row(cl(), ch).joint_ok is None


class FakeClf:
    def __init__(self, errors_at=()):
        self.errors_at, self.n = set(errors_at), 0

    def classify(self, text, ctx):
        self.n += 1
        return cl(is_ticket=None, area=None, priority=None, nh=True, err=True) if int(text) in self.errors_at else cl()


def items(n):
    return [{"message_id": f"m{i}", "text": str(i)} for i in range(n)]


CTX = ClassifyContext("t", None, 1, "e")


def run(clf, n, kind="audit", abort=0.02, batch=10, root=None):
    kw = {} if root is None else {"kill_root": root}
    return list(score_set(clf, items(n), kind, "s", "0001", None, CTX, lambda it: T, 2, batch, abort, **kw))


def test_score_set_batches_and_counts_errors_wrong():
    batches = run(FakeClf(errors_at={3}), 100)
    assert len(batches) == 10 and sum(len(b) for b in batches) == 100
    assert sum(r.joint_ok == 0 for b in batches for r in b) == 1


def test_too_many_errors_abort():
    with pytest.raises(ScoringAborted):
        run(FakeClf(errors_at=set(range(0, 30))), 100)


def test_kill_file_between_batches_stops_gate_but_not_audit(tmp_path):
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "KILL").write_text("")
    from rsi.interfaces import KillRefused

    with pytest.raises(KillRefused):
        run(FakeClf(), 30, kind="gate_a", root=tmp_path)
    assert len(run(FakeClf(), 30, kind="audit", root=tmp_path)) == 3
