import json

from rsi.arms.few_shot import Retriever, make_arm_b
from rsi.interfaces import ClassifyContext, ModelResponse, PromptSpec

BASE = open("prompts/baseline.md").read()


def labels(*texts, start=0):
    return [{"label_id": f"l{start + i}", "text": t, "final_area": "sync", "final_priority": "P2"} for i, t in enumerate(texts)]


def ctx(team, ls):
    return ClassifyContext("2027-01-05T10:00:00", team, 1, "e", labels_view=lambda: ls)


def test_returns_the_k_most_similar_in_order(team):
    ls = labels("bookmarks sidebar crash", "pdf viewer blank page", "bookmarks import fails", "theme colours wrong", "bookmarks sidebar empty")
    got = Retriever(2)("bookmarks sidebar broken", ctx(team, ls))
    assert [g["label_id"] for g in got] == ["l0", "l4"]


def test_ties_break_by_label_id_and_fewer_than_k_returns_all(team):
    ls = labels("same words here", "same words here", "same words here")
    assert [g["label_id"] for g in Retriever(2)("same words here and more", ctx(team, ls))] == ["l0", "l1"]
    assert len(Retriever(8)("anything", ctx(team, labels("a b c", "d e f")))) == 2


def test_no_labels_gives_no_examples_and_a_label_with_the_same_text_is_skipped(team):
    assert Retriever(8)("x", ctx(team, [])) == []
    assert Retriever(8)("exactly this", ctx(team, labels("exactly this"))) == []


class Echo:
    def __init__(self):
        self.reqs = []

    def complete(self, req):
        self.reqs.append(req)
        t = '{"is_ticket": true, "area": "sync", "priority": "P2"}'
        return ModelResponse(t, json.loads(t), "m", "v", 1, False, "c")


def test_arm_b_puts_at_most_k_examples_in_the_prompt_and_records_their_ids(team):
    p = Echo()
    clf = make_arm_b(p, PromptSpec("0001", BASE), k=3, example_chars=300)
    ls = labels(*[f"bookmarks problem number {i}" for i in range(10)])
    c = clf.classify("bookmarks problem", ctx(team, ls))
    system = p.reqs[0].system
    assert sum(1 for line in system.splitlines() if line.startswith("Example message:")) == 3
    assert c.example_ids is not None and len(c.example_ids) == 3 and set(c.example_ids) <= {x["label_id"] for x in ls}
    assert c.prompt_hash != clf._base_hash  # examples are part of the identity


def test_arm_b_with_no_labels_matches_the_plain_baseline(team):
    p = Echo()
    c = make_arm_b(p, PromptSpec("0001", BASE), 8, 300).classify("q", ctx(team, []))
    assert "Examples of correct answers" not in p.reqs[0].system and c.example_ids == []


def test_arm_b_inherits_the_core_retry_and_needs_human(team):
    class Bad(Echo):
        def complete(self, req):
            self.reqs.append(req)
            return ModelResponse("nope", None, "m", "v", 1, False, "c")

    p = Bad()
    c = make_arm_b(p, PromptSpec("0001", BASE), 8, 300).classify("q", ctx(team, []))
    assert c.needs_human and [r.repeat_index for r in p.reqs] == [0, 1]
