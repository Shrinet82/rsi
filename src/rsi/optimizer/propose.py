"""The optimizer: text in, text out. It may import only the standard library, rsi.interfaces and rsi.kill.

One summarize call, then one rewrite call per variant; the candidates (editable text only) are written to quarantine.
It receives the provider as an argument, reads only the paths it is handed, and writes only into `quarantine_dir`.
"""
from __future__ import annotations

import json
from pathlib import Path

from rsi import kill
from rsi.interfaces import ModelProvider, ModelRequest

SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
VARIANTS = (
    ("minimal", "Change at most three sentences of the current text."),
    ("by_area", "Regroup the rules by area, one short rule per confused area."),
    ("contrast", "Add one contrasting rule for each of the three most frequent confusions."),
)


class ProposerFailed(Exception):
    """The model returned no usable JSON twice for one call."""


def _check_kill(kill_root: Path | None) -> None:
    kill.check() if kill_root is None else kill.check(kill_root)


RETRY_HINT = '\n\nYour previous reply was not usable. Reply with exactly one JSON object {"text": "<one string>"} and nothing else.'


def _usable(parsed: object) -> str | None:
    """The text of a reply shaped {"text": ...}; a list of strings (models often return one line each) is joined by newlines."""
    if not isinstance(parsed, dict) or set(parsed) != {"text"}:
        return None
    t = parsed["text"]
    if isinstance(t, str):
        return t
    if isinstance(t, list) and t and all(isinstance(x, str) for x in t):
        return "\n".join(t)
    return None


def _ask(provider: ModelProvider, system: str, user: str, episode_id: str, run_id: str, kill_root: Path | None) -> str:
    """Two tries. At temperature 0 an identical request gives an identical reply, so the retry adds a short hint."""
    for repeat in (0, 1):
        _check_kill(kill_root)
        resp = provider.complete(ModelRequest(system=system, user=user + (RETRY_HINT if repeat else ""), json_schema=SCHEMA,
                                              caller="proposer", episode_id=episode_id, run_id=run_id, repeat_index=repeat))
        text = _usable(resp.parsed)
        if text is not None:
            return text
    raise ProposerFailed("no usable JSON after one retry")


def propose(
    provider: ModelProvider,
    episode_id: str,
    run_id: str,
    quarantine_dir: Path,
    active_editable_text: str,
    current_area_names: list[str],
    retired_area_names: list[str],
    summarize_template: str,
    rewrite_template: str,
    input_path: Path,
    kill_root: Path | None = None,
) -> list[Path]:
    """Write candidates c1.txt to c3.txt (editable text only) into `quarantine_dir` and return their paths."""
    rows = [json.loads(line) for line in input_path.read_text().splitlines() if line.strip()]
    lines = [f'{i}. bot said {r["predicted_area"]}/{r["predicted_priority"]}, correct {r["final_area"]}/{r["final_priority"]}: {r["excerpt"]}'
             for i, r in enumerate(rows, 1)]
    patterns = _ask(provider, summarize_template, "ROWS:\n" + "\n".join(lines), episode_id, run_id, kill_root)
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    for stale in quarantine_dir.glob("c[1-9].txt"):
        stale.unlink()
    out: list[Path] = []
    for i, (name, instruction) in enumerate(VARIANTS, 1):
        user = (f"CURRENT:\n{active_editable_text}\nEND\nPATTERNS:\n{patterns}\nAREAS: {', '.join(current_area_names)}\n"
                f"DO NOT MENTION: {', '.join(retired_area_names) or 'none'}\nVARIANT: {name}\n{instruction}")
        text = _ask(provider, rewrite_template, user, episode_id, run_id, kill_root)
        p = quarantine_dir / f"c{i}.txt"
        p.write_text(text)
        out.append(p)
    return out
