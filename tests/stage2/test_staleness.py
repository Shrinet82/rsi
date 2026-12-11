"""Arms B and D and the optimizer input builder all use `current_labels`, so a retired area's labels vanish after the drift."""
import json

from rsi.arms.few_shot import Retriever
from rsi.arms.tfidf_ref import TfidfClassifier
from rsi.interfaces import ClassifyContext, OverrideEvent
from rsi.ownership.authority import submit_override
from rsi.ownership.labels import current_labels, derive_labels
from rsi.ownership.optimizer_input import build_input


def make(conn, history, team, make_decision, n_ui=12):
    for i in range(n_ui):
        mid = make_decision(f"ui{i}", area="ui-chrome", owner="eve", text=f"toolbar button layout broken case {i}", priority="P3")
        submit_override(conn, OverrideEvent(message_id=mid, actor="eve", sim_time="2027-01-05T10:00:00", new_priority="P2"), team, 24, 2)
    mid = make_decision("sy1", area="sync", owner="ben", text="sync password device list", priority="P3")
    submit_override(conn, OverrideEvent(message_id=mid, actor="ben", sim_time="2027-01-05T10:00:00", new_priority="P2"), team, 24, 2)
    derive_labels(conn, history, "2027-02-01T00:00:00", 48)


def test_retriever_never_returns_a_retired_area_label_after_the_drift(conn, history, team, make_decision):
    make(conn, history, team, make_decision)
    before = Retriever(20)("toolbar button", ClassifyContext("t", history.v1, 1, "e", labels_view=lambda: current_labels(conn, history.v1)))
    after = Retriever(20)("toolbar button", ClassifyContext("t", history.v2, 2, "e", labels_view=lambda: current_labels(conn, history.v2)))
    assert {x["final_area"] for x in before} == {"ui-chrome", "sync"}
    assert {x["final_area"] for x in after} == {"sync"}


def test_tfidf_arm_drops_the_retired_labels(conn, history, team, make_decision):
    make(conn, history, team, make_decision)
    clf1 = TfidfClassifier("2027-01-04T00:00:00", 10)
    c1 = clf1.classify("toolbar button layout broken", ClassifyContext("2027-01-05T10:00:00", history.v1, 1, "e", labels_view=lambda: current_labels(conn, history.v1)))
    clf2 = TfidfClassifier("2027-01-04T00:00:00", 10)
    c2 = clf2.classify("toolbar button layout broken", ClassifyContext("2027-01-05T10:00:00", history.v2, 2, "e", labels_view=lambda: current_labels(conn, history.v2)))
    assert c1.area == "ui-chrome"  # 13 labels, trained
    assert c2.area == "sync"  # 1 current label: the fallback uses only labels that are still current


def test_optimizer_input_drops_the_retired_labels(conn, history, team, make_decision, tmp_path):
    make(conn, history, team, make_decision)
    p = tmp_path / "in.jsonl"
    build_input(conn, history.v2, p, 100, 300)
    assert {json.loads(x)["final_area"] for x in p.read_text().splitlines()} == {"sync"}
