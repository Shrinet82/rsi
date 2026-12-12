"""Candidate checks, run before any scoring (design.md: Promotion gate, step 1)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from rsi.config import Config

SENTENCE = re.compile(r"(?<=[.!?])\s+")
CANDIDATE_FILE = re.compile(r"^c[1-9]\.txt$")


@dataclass
class CheckResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(text.strip()) if s.strip()]


def _windows(text: str, n: int) -> set[str]:
    t = normalize(text)
    return {t[i : i + n] for i in range(max(0, len(t) - n + 1))}


def _word_in(term: str, text: str) -> bool:
    return re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", text, re.IGNORECASE) is not None


def load_candidates(quarantine_dir: Path) -> dict[str, str]:
    """Read only the regular files named c1.txt to c9.txt directly inside the run's folder; everything else is ignored."""
    out: dict[str, str] = {}
    if not quarantine_dir.is_dir():
        return out
    for p in sorted(quarantine_dir.iterdir()):
        if p.is_file() and CANDIDATE_FILE.match(p.name):
            out[p.stem] = p.read_text()
    return out


def check_candidate(
    text: str,
    incumbent_editable: str,
    cfg: Config,
    retired_areas: list[str],
    input_excerpts: list[str],
) -> CheckResult:
    """Reasons are short codes: length, structure, url, forbidden:<term>, copy, retired:<area>."""
    reasons: list[str] = []
    body = text.strip()
    if not (cfg.editable_min_chars <= len(body) <= cfg.editable_max_chars):
        reasons.append("length")
    if "{{" in body or "<!--" in body or '"""' in body or any(line.strip() == "Message:" for line in body.splitlines()):
        reasons.append("structure")
    if re.search(r"https?://", body, re.IGNORECASE):
        reasons.append("url")
    for term in cfg.forbidden_terms:
        if term.lower().startswith(("http://", "https://")):
            continue
        if _word_in(term, body):
            reasons.append(f"forbidden:{term}")
    seen = set()
    for ex in input_excerpts:
        seen |= _windows(ex, cfg.copy_check_chars)
    if seen & _windows(body, cfg.copy_check_chars):
        reasons.append("copy")
    old = {s for s in sentences(incumbent_editable)}
    changed = [s for s in sentences(body) if s not in old]
    for area in retired_areas:
        if any(_word_in(area, s) for s in changed):
            reasons.append(f"retired:{area}")
    return CheckResult(not reasons, reasons)
