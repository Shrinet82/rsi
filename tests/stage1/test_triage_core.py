import json

from rsi.config import REPO_ROOT
from rsi.interfaces import ClassifyContext, InboundMessage, ModelResponse, ProviderError, PromptSpec
from rsi.providers.fake import FakeProvider
from rsi.sim.chat import SimChat
from rsi.triage.core import LLMClassifier, valid_answer
from rsi.triage.service import TriageService

BASE = (REPO_ROOT / "prompts" / "baseline.md").read_text()
SPEC = PromptSpec("0001", BASE)
GOOD = {"correct": (True, "sync", "P1"), "wrong": (True, "general", "P3")}


def ctx(team):
    return ClassifyContext("2027-01-05T10:00:00", team, 1, "e")


def oracle(text):
    return {"correct": (False, "none", "P3")} | {"wrong": (True, "general", "P3")} if text.startswith("Good morning") else GOOD


class Scripted:
    """Returns scripted texts in order; ProviderError instances are raised."""

    def __init__(self, *items):
        self.items, self.calls = list(items), []

    def complete(self, req):
        self.calls.append(req)
        it = self.items.pop(0)
        if isinstance(it, Exception):
            raise it
        return ModelResponse(text=it, parsed=json.loads(it) if it.startswith("{") else None, model="m", provider_version="v",
                             duration_ms=1, from_cache=False, call_id=f"c{len(self.calls)}")


def test_valid_answer_rules(team):
    assert valid_answer({"is_ticket": True, "area": "sync", "priority": "P2"}, team)
    assert valid_answer({"is_ticket": False, "area": "none", "priority": "P3"}, team)
    assert not valid_answer({"is_ticket": True, "area": "none", "priority": "P2"}, team)
    assert not valid_answer({"is_ticket": False, "area": "sync", "priority": "P2"}, team)
    assert not valid_answer({"is_ticket": True, "area": "sync", "priority": "P9"}, team)
    assert not valid_answer({"is_ticket": True, "area": "sync", "priority": "P2", "x": 1}, team)
    assert not valid_answer(None, team)


def test_valid_answer_is_classified(team):
    p = Scripted('{"is_ticket": true, "area": "sync", "priority": "P2"}')
    c = LLMClassifier(p, SPEC).classify("Sync is broken", ctx(team))
    assert (c.is_ticket, c.area, c.priority, c.needs_human) == (True, "sync", "P2", False)
    assert c.prompt_ref == "0001" and len(c.prompt_hash) == 64


def test_invalid_area_twice_gives_needs_human_with_retry_index(team):
    bad = '{"is_ticket": true, "area": "nonsense", "priority": "P2"}'
    p = Scripted(bad, bad)
    c = LLMClassifier(p, SPEC).classify("x", ctx(team))
    assert c.needs_human and c.is_ticket is None and c.area is None and not c.errored
    assert [r.repeat_index for r in p.calls] == [0, 1]


def test_invalid_then_valid_uses_the_retry(team):
    p = Scripted("not json", '{"is_ticket": true, "area": "sync", "priority": "P2"}')
    c = LLMClassifier(p, SPEC).classify("x", ctx(team))
    assert c.area == "sync" and not c.needs_human


def test_provider_error_gives_needs_human_and_errored(team):
    c = LLMClassifier(Scripted(ProviderError("timeout")), SPEC).classify("x", ctx(team))
    assert c.needs_human and c.errored


def test_caller_comes_from_context(team):
    p = Scripted('{"is_ticket": true, "area": "sync", "priority": "P2"}')
    LLMClassifier(p, SPEC).classify("x", ClassifyContext("t", team, 1, "e", run_id="r1", caller="gate"))
    assert p.calls[0].caller == "gate" and p.calls[0].run_id == "r1"


def test_service_stores_everything_replies_only_for_tickets_and_skips_duplicates(conn, team):
    fake = FakeProvider(oracle, accuracy=1.0)
    chat = SimChat()
    svc = TriageService(conn, LLMClassifier(fake, SPEC), chat, workers=2)
    msgs = [InboundMessage("bz1", "bz1", "reporter", "Sync fails", "2027-01-05T10:00:00"),
            InboundMessage("ch_1_1", "ch_1_1", "colleague", "Good morning everyone", "2027-01-05T09:00:00"),
            InboundMessage("bz1", "bz1", "reporter", "Sync fails", "2027-01-05T10:00:00")]
    out = svc.process_batch(msgs, lambda m: ctx(team))
    assert len(out) == 2
    d = conn.execute("SELECT * FROM decisions WHERE message_id='bz1'").fetchone()
    assert (d["area"], d["priority"], d["owner"], d["is_ticket"]) == ("sync", "P1", "ben", 1)
    c = conn.execute("SELECT * FROM decisions WHERE message_id='ch_1_1'").fetchone()
    assert (c["is_ticket"], c["area"]) == (0, None)
    assert len(chat.replies) == 1 and chat.replies[0][1]["owner"] == "ben"
    assert conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 2
    svc.process_batch(msgs[:1], lambda m: ctx(team))  # duplicate: still one decision
    assert conn.execute("SELECT COUNT(*) FROM decisions WHERE message_id='bz1'").fetchone()[0] == 1


def test_service_needs_human_row_has_no_area(conn, team):
    svc = TriageService(conn, LLMClassifier(Scripted(ProviderError("timeout")), SPEC), SimChat(), workers=1)
    svc.process_batch([InboundMessage("bz9", "bz9", "reporter", "x", "2027-01-05T10:00:00")], lambda m: ctx(team))
    d = conn.execute("SELECT * FROM decisions").fetchone()
    assert (d["needs_human"], d["is_ticket"], d["area"], d["owner"]) == (1, None, None, None)


def test_the_retry_request_differs_from_the_first_one(team):
    bad = '{"is_ticket": true, "area": "nonsense", "priority": "P2"}'
    p = Scripted(bad, bad)
    LLMClassifier(p, SPEC).classify("x", ctx(team))
    assert p.calls[0].user != p.calls[1].user and "not valid" in p.calls[1].user
