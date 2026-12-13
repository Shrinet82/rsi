import json

import pytest

from rsi.app import AppError, Workspace, init_workspace, ticket_id_for
from rsi.cli import main
from rsi.providers.fake import FakeProvider

BILLING = [f"refund request {i}: customer card was charged twice for the invoice" for i in range(50)]
FRONTEND = [f"button {i} on the settings page is misaligned and the css looks off" for i in range(50)]


def llm_with_wrong_priority():
    """Right area every time, priority always P2 (the truth below is P1 for billing, P3 for frontend)."""
    def oracle(text):
        area = "billing" if "refund" in text else "frontend"
        return {"correct": (True, area, "P2"), "wrong": (True, area, "P2")}
    return FakeProvider(oracle, 1.0)


@pytest.fixture
def ws(tmp_path):
    init_workspace(tmp_path / "w")
    return Workspace.open(tmp_path / "w")


def test_init_writes_the_files_once_and_open_needs_a_workspace(tmp_path):
    assert len(init_workspace(tmp_path / "w")) == 3 and init_workspace(tmp_path / "w") == []
    with pytest.raises(AppError, match="rsi init"):
        Workspace.open(tmp_path / "missing")


def test_triage_stores_each_ticket_once_with_its_owner(ws):
    first = ws.triage([(None, BILLING[0]), ("x1", FRONTEND[0])], llm_with_wrong_priority())
    assert [(r["ticket_id"], r["area"], r["owner"], r["from_learner"]) for r in first] == [
        (ticket_id_for(BILLING[0]), "billing", "carol", "-"), ("x1", "frontend", "alice", "-")]
    again = ws.triage([("x1", "different text")], llm_with_wrong_priority())
    assert again[0]["text"] == FRONTEND[0] and ws.status()["tickets"] == 2


def test_correct_validates_the_ticket_area_and_priority(ws):
    ws.triage([("x1", FRONTEND[0])], llm_with_wrong_priority())
    assert ws.correct("x1", "frontend", "P3")["priority"] == "P3"
    for args, match in ((("nope", "frontend", "P3"), "unknown ticket"), (("x1", "mars", "P3"), "unknown area"),
                        (("x1", "frontend", "P9"), "unknown priority")):
        with pytest.raises(AppError, match=match):
            ws.correct(*args)


def test_improve_skips_with_too_few_corrections(ws):
    ws.triage([("x1", FRONTEND[0])], llm_with_wrong_priority())
    ws.correct("x1", "frontend", "P3")
    assert ws.improve()["status"] == "skipped"


def test_the_gate_promotes_trusting_the_learner_when_it_beats_the_llm_and_triage_then_uses_it(ws):
    llm = llm_with_wrong_priority()
    rows = ws.triage([(f"b{i}", t) for i, t in enumerate(BILLING)] + [(f"f{i}", t) for i, t in enumerate(FRONTEND)], llm)
    assert all(r["priority"] == "P2" for r in rows)
    for i in range(50):
        ws.correct(f"b{i}", "billing", "P1")
        ws.correct(f"f{i}", "frontend", "P3")
    out = ws.improve()
    assert out["status"] == "promoted" and out["gain_points"] >= 2 and out["candidate"]["tau_priority"] <= 1.0
    assert ws.status()["active_settings"] == out["candidate"]
    (new,) = ws.triage([(None, "refund request 99: customer card was charged twice for the invoice")], llm)
    assert (new["priority"], new["llm_priority"], new["from_learner"]) == ("P1", "P2", "priority")
    assert ws.improve()["status"] == "rejected"  # nothing better than what is active now


def test_an_llm_that_is_already_right_is_never_overridden(ws):
    def oracle(text):
        return {"correct": (True, "billing", "P1") if "refund" in text else (True, "frontend", "P3"), "wrong": (False, "none", "P3")}
    ws.triage([(f"b{i}", t) for i, t in enumerate(BILLING)] + [(f"f{i}", t) for i, t in enumerate(FRONTEND)], FakeProvider(oracle, 1.0))
    for i in range(50):
        ws.correct(f"b{i}", "billing", "P1")
        ws.correct(f"f{i}", "frontend", "P3")
    assert ws.improve()["status"] == "rejected" and ws.status()["active_settings"]["tau_priority"] > 1.0


def test_cli_end_to_end_with_the_dry_run_provider(tmp_path, capsys):
    w = str(tmp_path / "w")
    assert main(["-w", w, "init"]) == 0
    (tmp_path / "w" / "config.yaml").write_text("provider: fake\n")
    assert main(["-w", w, "triage", "the login page crashes"]) == 0
    row = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert row["area"] == "frontend" and row["priority"] == "P3"
    assert main(["-w", w, "correct", row["ticket_id"], "backend", "P1"]) == 0
    assert main(["-w", w, "correct", row["ticket_id"], "mars", "P1"]) == 2
    capsys.readouterr()
    assert main(["-w", w, "status"]) == 0 and json.loads(capsys.readouterr().out)["corrections"] == 1
    (tmp_path / "w" / "config.yaml").write_text("colour: blue\n")
    assert main(["-w", w, "status"]) == 2
