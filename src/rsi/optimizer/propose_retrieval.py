"""The arm E proposer: settings in, settings out. It may import only the standard library, rsi.interfaces and rsi.kill.

One call returns 3 candidate retrieval settings as plain dicts; the caller clamps them to the bounds. The proposer never
sees ticket text: its input is the incumbent settings, the settings tried so far with their scores, and confusion counts.
"""
from __future__ import annotations

import json
from pathlib import Path

from rsi import kill
from rsi.interfaces import ModelProvider, ModelRequest

SCHEMA = {"type": "object", "properties": {"candidates": {"type": "array", "items": {"type": "object"}}}, "required": ["candidates"]}
RETRY_HINT = '\n\nYour previous reply was not usable. Reply with exactly one JSON object {"candidates": [{...}, {...}, {...}]} and nothing else.'


def _usable(parsed: object) -> list[dict] | None:
    if not isinstance(parsed, dict) or not isinstance(parsed.get("candidates"), list):
        return None
    out = [c for c in parsed["candidates"] if isinstance(c, dict)]
    return out or None


def propose_settings(provider: ModelProvider, episode_id: str, run_id: str, template: str, incumbent: dict,
                     tried: list[tuple[dict, float]], confusions: list[tuple[str, int]], kill_root: Path | None = None) -> list[dict]:
    """Up to 3 raw candidate dicts; an empty list after two unusable replies (the caller fills with mutations)."""
    user = (f"CURRENT: {json.dumps(incumbent, sort_keys=True)}\n"
            "TRIED (settings -> joint accuracy on the scoring set):\n"
            + "\n".join(f"{json.dumps(s, sort_keys=True)} -> {acc:.3f}" for s, acc in tried) + "\n"
            "MOST FREQUENT MISTAKES OF CURRENT (bot answer -> correct answer: count):\n"
            + ("\n".join(f"{k}: {n}" for k, n in confusions) or "none"))
    for repeat in (0, 1):
        kill.check() if kill_root is None else kill.check(kill_root)
        resp = provider.complete(ModelRequest(system=template, user=user + (RETRY_HINT if repeat else ""), json_schema=SCHEMA,
                                              caller="proposer", episode_id=episode_id, run_id=run_id, repeat_index=repeat))
        got = _usable(resp.parsed)
        if got is not None:
            return got[:3]
    return []
