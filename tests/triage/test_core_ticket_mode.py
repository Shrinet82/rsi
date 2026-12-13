import json

from rsi.interfaces import ClassifyContext, ModelResponse, PromptSpec, ProviderError
from rsi.ownership.team import Area, Team
from rsi.triage.core import LLMClassifier, ticket_schema, valid_ticket_answer

TICKET_FRAME = """Reply with area and priority.
<!-- INSTRUCTIONS:BEGIN -->
Choose well.
<!-- INSTRUCTIONS:END -->
Areas:
{{AREAS}}
Priorities: {{PRIORITIES}}
{{EXAMPLES}}
Message:
\"\"\"
{{TICKET}}
\"\"\"
"""

TEAM = Team(1, {"billing": Area("", "payments"), "frontend": Area("", "pages")}, {}, ("P1", "P2", "P3"))
CTX = ClassifyContext("2027-01-01T00:00:00", TEAM, 1, "t")


class Scripted:
    """Returns the scripted replies in order (a dict is a parsed reply, an exception is raised)."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def complete(self, request):
        self.requests.append(request)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        text = json.dumps(r)
        return ModelResponse(text, r, "m", "v", 1, False, "c1", input_tokens=100, output_tokens=7, cost_usd=0.001)


def classify(*replies):
    p = Scripted(*replies)
    return LLMClassifier(p, PromptSpec("x", TICKET_FRAME), ticket_mode=True).classify("Checkout fails", CTX), p


def test_ticket_mode_asks_for_two_keys_and_records_usage():
    cl, p = classify({"area": "billing", "priority": "P1"})
    assert (cl.is_ticket, cl.area, cl.priority, cl.needs_human) == (True, "billing", "P1", False)
    assert cl.usage == [{"model": "m", "input_tokens": 100, "output_tokens": 7, "cost_usd": 0.001}]
    assert p.requests[0].json_schema == ticket_schema(TEAM) and "is_ticket" not in p.requests[0].json_schema["properties"]


def test_ticket_mode_tolerates_is_ticket_but_rejects_anything_else():
    assert valid_ticket_answer({"area": "billing", "priority": "P2", "is_ticket": True}, TEAM)
    for bad in ({"area": "billing"}, {"area": "mars", "priority": "P1"}, {"area": "billing", "priority": "P9"},
                {"area": "billing", "priority": "P1", "why": "x"}, None):
        assert not valid_ticket_answer(bad, TEAM)


def test_ticket_mode_retries_once_with_the_two_key_hint_then_needs_human():
    cl, p = classify({"area": "mars", "priority": "P1"}, {"area": "billing", "priority": "P2"})
    assert (cl.area, cl.priority, len(cl.usage)) == ("billing", "P2", 2) and "the two keys" in p.requests[1].user
    cl, _ = classify({"nope": 1}, {"nope": 2})
    assert cl.needs_human and not cl.errored and len(cl.usage) == 2


def test_provider_errors_keep_their_kind_and_the_usage_so_far():
    cl, _ = classify({"bad": 1}, ProviderError("config", "model not enabled"))
    assert cl.errored and cl.needs_human and cl.error_kind == "config" and len(cl.usage) == 1


def test_research_mode_is_unchanged():
    p = Scripted({"is_ticket": False, "area": "none", "priority": "P3"})
    cl = LLMClassifier(p, PromptSpec("x", TICKET_FRAME)).classify("thanks all", CTX)
    assert (cl.is_ticket, cl.area, cl.needs_human) == (False, None, False) and "is_ticket" in p.requests[0].json_schema["required"]
