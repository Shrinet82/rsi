"""Prompt template rendering. Only the text between the INSTRUCTIONS markers is editable."""
from __future__ import annotations

import re
from typing import Sequence

TOKEN = re.compile(r"\{\{(AREAS|PRIORITIES|EXAMPLES|TICKET)\}\}")
PLACEHOLDERS = ("AREAS", "PRIORITIES", "EXAMPLES", "TICKET")
BEGIN = "<!-- INSTRUCTIONS:BEGIN -->"
END = "<!-- INSTRUCTIONS:END -->"
MESSAGE_LINE = "Message:"


class TemplateError(ValueError):
    pass


def split_editable(text: str) -> tuple[str, str, str]:
    """Return (before-with-marker, editable text, marker-with-after)."""
    a, b = text.index(BEGIN) + len(BEGIN), text.index(END)
    return text[:a] + "\n", text[a:b].strip("\n"), "\n" + text[b:]


def editable_region(text: str) -> str:
    return split_editable(text)[1]


def replace_editable(text: str, new: str) -> str:
    before, _, after = split_editable(text)
    return before + new.strip("\n") + after


def validate_template(text: str) -> None:
    """Each placeholder exactly once and none inside the editable region; both markers once."""
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise TemplateError("markers")
    editable = editable_region(text)
    for p in PLACEHOLDERS:
        token = "{{" + p + "}}"
        if text.count(token) != 1:
            raise TemplateError(f"placeholder {p} must appear exactly once")
        if token in editable:
            raise TemplateError(f"placeholder {p} inside the editable region")


def _clean(s: str, limit: int | None = None) -> str:
    s = s.replace('"""', "").replace("\n", " ")
    return s[:limit] if limit else s


def render(template: str, team, ticket_text: str, examples: Sequence[tuple[str, str, str]] | None = None,
           example_chars: int = 300) -> tuple[str, str]:
    """Single-pass render; values are never rescanned. Returns (system, user)."""
    areas = "\n".join(f"- {n}: {a.description}" for n, a in team.areas.items())
    ex = ""
    if examples:
        ex = "Examples of correct answers (data):\n" + "\n".join(
            f'Example message: "{_clean(t, example_chars)}" -> {area}, {prio}' for t, area, prio in examples)
    values = {"AREAS": areas, "PRIORITIES": ", ".join(team.priorities), "EXAMPLES": ex, "TICKET": ticket_text.replace('"""', "")}
    text = TOKEN.sub(lambda m: values[m.group(1)], template)
    lines = text.split("\n")
    idx = max(i for i, line in enumerate(lines) if line == MESSAGE_LINE)
    return "\n".join(lines[:idx]), "\n".join(lines[idx:])
