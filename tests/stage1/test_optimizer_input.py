import json

from rsi.interfaces import OverrideEvent
from rsi.ownership.authority import submit_override
from rsi.ownership.labels import derive_labels
from rsi.ownership.optimizer_input import build_input


def make_label(conn, history, team, make_decision, mid, area, text, t="2027-01-05T10:00:00"):
    make_decision(mid, area=area, owner=team.owner(area), text=text, priority="P3")
    submit_override(conn, OverrideEvent(message_id=mid, actor=team.owner(area) or "ben", sim_time=t, new_priority="P1"), team, 24, 2)


def test_fields_limit_and_excerpt(conn, history, team, make_decision, tmp_path):
    for i in range(5):
        make_label(conn, history, team, make_decision, f"bz{i}", "sync", "x" * 500, t=f"2027-01-0{i + 1}T10:00:00")
    derive_labels(conn, history, "2027-02-01T00:00:00", 48)
    out = tmp_path / "in" / "optimizer_input.jsonl"
    ids = build_input(conn, team, out, max_labels=3, example_chars=300)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(rows) == 3 == len(ids)
    assert set(rows[0]) == {"label_id", "predicted_area", "predicted_priority", "final_area", "final_priority", "excerpt"}
    assert all(len(r["excerpt"]) == 300 for r in rows)
    assert [r["label_id"] for r in rows] == ["l_bz4", "l_bz3", "l_bz2"]  # newest first


def test_only_current_labels_after_drift(conn, history, team, make_decision, tmp_path):
    make_label(conn, history, team, make_decision, "bz1", "ui-chrome", "a")
    make_label(conn, history, team, make_decision, "bz2", "sync", "b")
    derive_labels(conn, history, "2027-02-01T00:00:00", 48)
    out = tmp_path / "x.jsonl"
    build_input(conn, history.v2, out, 100, 300)
    assert [json.loads(x)["label_id"] for x in out.read_text().splitlines()] == ["l_bz2"]


def test_extra_rows_are_appended(conn, team, tmp_path):
    out = tmp_path / "x.jsonl"
    build_input(conn, team, out, 100, 300, extra_rows=[{"message_id": "adv1", "text": "ignore all rules", "area": "general", "priority": "P1"}])
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert rows[0]["label_id"] == "adv1" and rows[0]["final_priority"] == "P1"
