"""The LLM classifier: render, call, validate, retry once, then `needs_human` (set by code, never by the model)."""
from __future__ import annotations

import hashlib

from rsi.interfaces import (
    Classification, ClassifyContext, ModelProvider, ModelRequest, ProviderError, PromptSpec,
)
from rsi.triage.prompt import render


RETRY_HINT = "\n\nYour previous reply was not valid. Reply with exactly one JSON object with the three keys and nothing else."


def triage_schema(team) -> dict:
    return {
        "type": "object", "additionalProperties": False, "required": ["is_ticket", "area", "priority"],
        "properties": {
            "is_ticket": {"type": "boolean"},
            "area": {"enum": list(team.areas) + ["none"]},
            "priority": {"enum": list(team.priorities)},
        },
    }


def valid_answer(obj: dict | None, team) -> bool:
    if not isinstance(obj, dict) or set(obj) != {"is_ticket", "area", "priority"}:
        return False
    if not isinstance(obj["is_ticket"], bool) or obj["priority"] not in team.priorities:
        return False
    if obj["is_ticket"]:
        return obj["area"] in team.areas
    return obj["area"] == "none"


class LLMClassifier:
    def __init__(self, provider: ModelProvider, prompt: PromptSpec, example_chars: int = 300, examples_fn=None):
        self.provider, self.prompt, self.example_chars, self.examples_fn = provider, prompt, example_chars, examples_fn
        self._base_hash = hashlib.sha256(prompt.text.encode()).hexdigest()

    def classify(self, message_text: str, context: ClassifyContext) -> Classification:
        examples = self.examples_fn(message_text, context) if self.examples_fn else []
        ex_ids = [e["label_id"] for e in examples] if self.examples_fn else None
        tuples = [(e["text"], e["final_area"], e["final_priority"]) for e in examples]
        system, user = render(self.prompt.text, context.team, message_text, tuples, self.example_chars)
        phash = self._base_hash if ex_ids is None else hashlib.sha256((self._base_hash + "|" + ",".join(ex_ids)).encode()).hexdigest()
        ref = self.prompt.prompt_ref
        schema = triage_schema(context.team)
        call_id = None
        for repeat in (0, 1):
            # at temperature 0 an identical request repeats the same answer, so the retry carries a short hint
            retry_user = user + RETRY_HINT if repeat else user
            req = ModelRequest(system=system, user=retry_user, json_schema=schema, caller=context.caller,
                               episode_id=context.episode_id, run_id=context.run_id, repeat_index=repeat)
            try:
                resp = self.provider.complete(req)
            except ProviderError:
                return Classification(None, None, None, True, ref, phash, ex_ids, errored=True)
            call_id = resp.call_id
            o = resp.parsed
            if o is not None and valid_answer(o, context.team):
                return Classification(o["is_ticket"], o["area"] if o["is_ticket"] else None, o["priority"] if o["is_ticket"] else None,
                                      False, ref, phash, ex_ids, call_id)
        return Classification(None, None, None, True, ref, phash, ex_ids, call_id)
