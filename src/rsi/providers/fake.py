"""A deterministic fake provider for tests and smoke runs."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from typing import Callable

from rsi.interfaces import ModelRequest, ModelResponse, ProviderError, ProviderPaused

Oracle = Callable[[str], dict]  # text -> {"correct": (is_ticket, area, priority), "wrong": (is_ticket, area, priority)}
_MSG = re.compile(r'Message:\n"""\n(.*)\n"""\s*$', re.S)
_EDIT = re.compile(r"<!-- INSTRUCTIONS:BEGIN -->\n(.*?)\n<!-- INSTRUCTIONS:END -->", re.S)
_SENT = re.compile(r"(?<=[.!?])\s+")


def sentence_count(system: str) -> int:
    m = _EDIT.search(system)
    return len([s for s in _SENT.split(m.group(1).strip()) if s]) if m else 0


class FakeProvider:
    def __init__(self, oracle: Oracle, accuracy: float, seed: int = 0, bonus_per_sentence: float = 0.0, baseline_sentences: int = 0):
        self.oracle, self.accuracy, self.seed = oracle, accuracy, seed
        self.bonus, self.baseline_sentences = bonus_per_sentence, baseline_sentences
        self._fail: list[str] = []
        self._pause: list[str] = []
        self._lock = threading.Lock()

    def fail_next(self, kind: str) -> None:
        self._fail.append(kind)

    def pause_next(self, reason: str) -> None:
        self._pause.append(reason)

    def identity(self, request: ModelRequest) -> dict:
        return {"model": "fake", "temperature": 0, "max_tokens": 0, "provider_version": "fake-1"}

    def complete(self, request: ModelRequest) -> ModelResponse:
        with self._lock:
            if self._pause:
                raise ProviderPaused(self._pause.pop(0))
            if self._fail:
                raise ProviderError(self._fail.pop(0), "injected")
        if request.caller == "proposer":
            cur = re.search(r"CURRENT:\n(.*?)\nEND", request.user, re.S)
            var = re.search(r"VARIANT: (\w+)", request.user)
            text = ((cur.group(1) if cur else "") + f" Extra rule from the {var.group(1) if var else 'default'} variant.").strip()
            out = json.dumps({"text": text})
        else:
            m = _MSG.search(request.user)
            msg = m.group(1) if m else request.user
            u = int(hashlib.sha256(f"{self.seed}|{request.system}|{request.user}|{request.repeat_index}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
            acc = min(1.0, self.accuracy + self.bonus * max(0, sentence_count(request.system) - self.baseline_sentences))
            ans = self.oracle(msg)
            is_ticket, area, priority = ans["correct"] if u < acc else ans["wrong"]
            out = json.dumps({"is_ticket": is_ticket, "area": area, "priority": priority})
        return ModelResponse(text=out, parsed=json.loads(out), model="fake", provider_version="fake-1", duration_ms=1,
                             from_cache=False, call_id="", input_tokens=10, output_tokens=5, cost_usd=0.0)
