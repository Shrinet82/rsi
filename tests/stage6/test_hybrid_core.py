from types import SimpleNamespace

from rsi.arms import hybrid as hy
from rsi.interfaces import Classification, ClassifyContext


def lab(i, text, area, prio):
    return {"label_id": f"l{i:03d}", "text": text, "final_area": area, "final_priority": prio}


LABELS = ([lab(i, f"tab strip crash closing window number {i}", "ui-chrome", "P1") for i in range(10)]
          + [lab(10 + i, f"sync password account login error {i}", "sync", "P2") for i in range(10)])


def test_learner_is_untrained_below_the_minimum_or_with_a_single_class_and_predicts_nothing():
    small = hy.Learner(min_labels=30)
    small.fit(LABELS)
    assert not small.trained and small.predict(["tab crash"]) == [hy.NO_PREDICTION]
    one = hy.Learner(min_labels=2)
    one.fit([lab(1, "a b", "sync", "P2"), lab(2, "c d", "sync", "P3")])
    assert not one.trained


def test_learner_trained_on_separable_labels_is_right_and_confident():
    lr = hy.Learner(min_labels=5)
    lr.fit(LABELS)
    (a, pa, p, pp), (a2, _, p2, _) = lr.predict(["the tab strip crash when closing", "sync login password error"])
    assert (a, p, a2, p2) == ("ui-chrome", "P1", "sync", "P2") and pa > 0.6 and pp > 0.6


def test_refit_happens_only_when_the_labels_change():
    lr = hy.Learner(min_labels=5)
    lr.fit(LABELS)
    model = lr._model
    lr.fit(list(reversed(LABELS)))
    assert lr._model is model
    lr.fit(LABELS[:-1])
    assert lr._model is not model


def test_combine_uses_the_learner_per_field_only_at_or_above_the_threshold_and_only_for_current_areas():
    pred = ("sync", 0.8, "P1", 0.6)
    s = hy.HybridSettings(0.8, 0.7)
    assert hy.combine("pdf-files", "P3", pred, s) == ("sync", "P3", True, False)
    assert hy.combine("pdf-files", "P3", pred, hy.HybridSettings()) == ("pdf-files", "P3", False, False)
    assert hy.combine("pdf-files", "P3", pred, s, areas=["pdf-files"]) == ("pdf-files", "P3", False, False)


def row(ta, tp, pa, pp, ticket=1, nh=0):
    return {"truth_area": ta, "truth_priority": tp, "pred_area": pa, "pred_priority": pp, "pred_is_ticket": ticket, "needs_human": nh}


def test_joint_oks_follow_the_scoring_rule():
    rows = [row("sync", "P2", "sync", "P3"), row("sync", "P2", "sync", "P3", ticket=0), row("sync", "P2", "sync", "P3", nh=1)]
    preds = [("sync", 0.9, "P2", 0.9)] * 3
    assert hy.joint_oks(rows, preds, hy.HybridSettings(0.5, 0.5)) == [1, 0, 0]
    assert hy.joint_oks(rows, preds, hy.HybridSettings()) == [0, 0, 0]


def test_search_finds_the_best_pair_and_breaks_ties_toward_caution():
    rows = [row("sync", "P2", "sync", "P3")] * 4 + [row("tabs", "P1", "tabs", "P1")] * 4
    preds = [("sync", 0.72, "P2", 0.72)] * 4 + [("sync", 0.55, "P3", 0.55)] * 4
    best, acc = hy.search(rows, preds)
    assert acc == 1.0 and best == hy.HybridSettings(hy.NEVER, 0.7)  # area never helps: cautious; priority works from 0.6 to 0.7, take the higher
    nothing, acc0 = hy.search([row("a", "P1", "a", "P1")], [("b", 0.99, "P2", 0.99)])
    assert nothing == hy.HybridSettings() and acc0 == 1.0


def test_settings_round_trip_and_clamp():
    s = hy.HybridSettings(0.65, 0.8)
    assert hy.HybridSettings.from_dict(__import__("json").loads(s.to_json())) == s
    assert hy.HybridSettings.from_dict({"tau_area": "x", "tau_priority": 7}) == hy.HybridSettings(hy.NEVER, hy.NEVER)


class StubLLM:
    def __init__(self, cl):
        self.cl = cl

    def classify(self, text, ctx):
        return self.cl


def ctx(labels):
    return ClassifyContext("2027-03-01T00:00:00", SimpleNamespace(areas={"ui-chrome": 0, "sync": 0}), 1, "ep", labels_view=lambda: labels)


def test_classifier_keeps_the_llm_for_chatter_and_needs_human_and_marks_learner_fields():
    lr = hy.Learner(min_labels=5)
    chatter = Classification(False, None, None, False, "0001", "h")
    assert hy.HybridClassifier(StubLLM(chatter), lr, hy.HybridSettings(0.0, 0.0), "0002").classify("tab crash", ctx(LABELS)).is_ticket is False
    llm = Classification(True, "sync", "P3", False, "0001", "h")
    never = hy.HybridClassifier(StubLLM(llm), lr, hy.HybridSettings(), "0001").classify("tab strip crash closing", ctx(LABELS))
    assert (never.area, never.priority, never.prompt_hash) == ("sync", "P3", "h|L00")
    trust = hy.HybridClassifier(StubLLM(llm), lr, hy.HybridSettings(0.5, 0.5), "0002").classify("tab strip crash closing", ctx(LABELS))
    assert (trust.area, trust.priority, trust.prompt_ref, trust.prompt_hash) == ("ui-chrome", "P1", "0002", "h|L11")
