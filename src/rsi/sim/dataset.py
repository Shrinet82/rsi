"""Build the ticket dataset from raw Bugzilla records (Stage 0).

Order of operations: redact, cut, remove near-duplicates, cap per component.
Parameter defaults equal the values in implementation_plan.md section 2; Stage 1's config passes the same values.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Iterable

from sklearn.feature_extraction.text import TfidfVectorizer

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
URL = re.compile(r"https?://\S+")
DIGITS = re.compile(r"\d{6,}")

DEFAULT_TEXT_CHARS = 600
DEFAULT_NEAR_DUP_COSINE = 0.9
DEFAULT_MAX_PER_COMPONENT = 400
DEFAULT_SEED = 20261211

FIELDS = ("message_id", "text", "component", "severity")


def redact(text: str) -> str:
    text = EMAIL.sub("<email>", text)
    text = URL.sub("<url>", text)
    return DIGITS.sub("<num>", text)


def make_text(summary: str, comment0: str, text_chars: int = DEFAULT_TEXT_CHARS) -> str:
    return redact(f"{summary}\n{comment0}".strip())[:text_chars]


def drop_near_duplicates(records: list[dict], cosine: float = DEFAULT_NEAR_DUP_COSINE) -> list[dict]:
    """Keep the earlier id of any pair whose TF-IDF cosine is at least `cosine`."""
    if len(records) < 2:
        return records
    ordered = sorted(records, key=lambda r: r["_id"])
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    matrix = vec.fit_transform([r["text"] for r in ordered])
    keep: list[int] = []
    for i in range(len(ordered)):
        if keep:
            sims = (matrix[i] @ matrix[keep].T).toarray()[0]
            if sims.max() >= cosine:
                continue
        keep.append(i)
    return [ordered[i] for i in keep]


def build(
    raw: Iterable[dict],
    components: set[str] | None = None,
    text_chars: int = DEFAULT_TEXT_CHARS,
    near_dup_cosine: float = DEFAULT_NEAR_DUP_COSINE,
    max_per_component: int = DEFAULT_MAX_PER_COMPONENT,
    seed: int = DEFAULT_SEED,
) -> list[dict]:
    """Return dataset records: exactly the keys in FIELDS."""
    by_comp: dict[str, list[dict]] = {}
    for b in raw:
        comp = b["component"]
        if components is not None and comp not in components:
            continue
        text = make_text(b.get("summary", ""), b.get("comment0", ""), text_chars)
        if not text.strip():
            continue
        by_comp.setdefault(comp, []).append(
            {"_id": int(b["id"]), "text": text, "component": comp, "severity": b.get("severity", "")}
        )
    rng = random.Random(seed)
    out: list[dict] = []
    for comp in sorted(by_comp):
        kept = drop_near_duplicates(by_comp[comp], near_dup_cosine)
        if len(kept) > max_per_component:
            kept = rng.sample(kept, max_per_component)
        out.extend(sorted(kept, key=lambda r: r["_id"]))
    return [
        {"message_id": f"bz{r['_id']}", "text": r["text"], "component": r["component"], "severity": r["severity"]}
        for r in out
    ]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_jsonl(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))


def fixture(records: list[dict], per_component: int = 20, total: int = 600, seed: int = DEFAULT_SEED) -> list[dict]:
    """A small committed sample: at least `per_component` per component, covering every severity value."""
    rng = random.Random(seed)
    by_comp: dict[str, list[dict]] = {}
    for r in records:
        by_comp.setdefault(r["component"], []).append(r)
    chosen: dict[str, dict] = {}
    for comp in sorted(by_comp):
        pool = by_comp[comp][:]
        rng.shuffle(pool)
        for r in pool[:per_component]:
            chosen[r["message_id"]] = r
    seen_sev = {r["severity"] for r in chosen.values()}
    for r in records:
        if r["severity"] not in seen_sev:
            chosen[r["message_id"]] = r
            seen_sev.add(r["severity"])
    rest = [r for r in records if r["message_id"] not in chosen]
    rng.shuffle(rest)
    for r in rest[: max(0, total - len(chosen))]:
        chosen[r["message_id"]] = r
    return sorted(chosen.values(), key=lambda r: r["message_id"])
