"""Arm E: arm B's classifier with evolvable retrieval settings (the loop changes these, never the prompt text)."""
from __future__ import annotations

import json
import random
import threading
from dataclasses import asdict, dataclass, fields
from datetime import datetime

from sklearn.feature_extraction.text import TfidfVectorizer

from rsi.interfaces import ClassifyContext, ModelProvider, PromptSpec, parse_time
from rsi.triage.core import LLMClassifier

ORDERS = ("similar_first", "similar_last")
FILE_NAME = "retrieval.json"


@dataclass(frozen=True)
class RetrievalConfig:
    k: int = 8
    example_chars: int = 300
    min_similarity: float = 0.0
    recency_half_life_days: int = 0  # 0 = off
    max_per_area: int = 0  # 0 = off
    order: str = "similar_first"

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    def key(self) -> tuple:
        return tuple(asdict(self)[f.name] for f in fields(self))


ARM_B = RetrievalConfig()


def _num(v: object, default: float) -> float:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def clamp(raw: dict) -> RetrievalConfig:
    """Any dict to a valid config: unknown keys ignored, missing keys from arm B, numbers clamped to the bounds."""
    b = ARM_B
    half = int(round(_num(raw.get("recency_half_life_days"), b.recency_half_life_days)))
    half = 0 if half <= 0 else min(120, max(7, half))
    order = raw.get("order", b.order)
    return RetrievalConfig(
        k=min(16, max(0, int(round(_num(raw.get("k"), b.k))))),
        example_chars=min(600, max(100, int(round(_num(raw.get("example_chars"), b.example_chars))))),
        min_similarity=round(min(0.5, max(0.0, _num(raw.get("min_similarity"), b.min_similarity))), 3),
        recency_half_life_days=half,
        max_per_area=min(8, max(0, int(round(_num(raw.get("max_per_area"), b.max_per_area))))),
        order=order if order in ORDERS else b.order,
    )


def mutate(cfg: RetrievalConfig, rng: random.Random) -> RetrievalConfig:
    """Change one setting by a small step (used to replace duplicate or unusable proposals)."""
    name = rng.choice(["k", "example_chars", "min_similarity", "recency_half_life_days", "max_per_area", "order"])
    d = asdict(cfg)
    if name == "k":
        d["k"] += rng.choice([-4, -2, 2, 4])
    elif name == "example_chars":
        d["example_chars"] += rng.choice([-100, -50, 50, 100])
    elif name == "min_similarity":
        d["min_similarity"] += rng.choice([-0.05, 0.05, 0.1])
    elif name == "recency_half_life_days":
        d["recency_half_life_days"] = rng.choice([0, 14, 30, 60]) if d["recency_half_life_days"] else rng.choice([14, 30, 60])
    elif name == "max_per_area":
        d["max_per_area"] = rng.choice([0, 2, 3, 4])
    else:
        d["order"] = ORDERS[1 - ORDERS.index(d["order"])]
    return clamp(d)


def fill(proposed: list[RetrievalConfig], incumbent: RetrievalConfig, tried: set[tuple], n: int, rng: random.Random) -> list[RetrievalConfig]:
    """Keep proposals that are new (not the incumbent, not tried, not repeated); top up with mutations of the incumbent."""
    seen = set(tried) | {incumbent.key()}
    out: list[RetrievalConfig] = []
    for c in proposed:
        if c.key() not in seen and len(out) < n:
            out.append(c)
            seen.add(c.key())
    for _ in range(200):
        if len(out) >= n:
            break
        c = mutate(incumbent, rng)
        if c.key() not in seen:
            out.append(c)
            seen.add(c.key())
    return out


class ConfigRetriever:
    """TF-IDF cosine over the current labels (as arm B), then the settings: recency weight, floor, per-area cap, k, order."""

    def __init__(self, cfg: RetrievalConfig):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._key: tuple | None = None
        self._vec: TfidfVectorizer | None = None
        self._matrix = None
        self._labels: list[dict] = []

    def __call__(self, text: str, ctx: ClassifyContext) -> list[dict]:
        cfg = self.cfg
        if cfg.k == 0:
            return []
        labels = ctx.labels_view() if ctx.labels_view else []
        labels = [lab for lab in labels if lab["text"] != text]
        if not labels:
            return []
        with self._lock:
            key = tuple(lab["label_id"] for lab in labels)
            if key != self._key:
                vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
                try:
                    self._matrix = vec.fit_transform([lab["text"] for lab in labels])
                    self._vec = vec
                except ValueError:
                    self._vec, self._matrix = None, None
                self._labels, self._key = labels, key
            vec, matrix, cur = self._vec, self._matrix, self._labels
            if vec is None or matrix is None:
                sims = [0.0] * len(cur)
            else:
                sims = list((vec.transform([text]) @ matrix.T).toarray()[0])
        scores = list(sims)
        if cfg.recency_half_life_days:
            now: datetime = parse_time(ctx.sim_time)
            for i, lab in enumerate(cur):
                age = max(0.0, (now - parse_time(lab["eligible_at"])).total_seconds() / 86400) if lab.get("eligible_at") else 0.0
                scores[i] = sims[i] * 0.5 ** (age / cfg.recency_half_life_days)
        order = sorted(range(len(cur)), key=lambda i: (-scores[i], cur[i]["label_id"]))
        picked: list[dict] = []
        per_area: dict[str, int] = {}
        for i in order:
            if len(picked) >= cfg.k:
                break
            if sims[i] < cfg.min_similarity:
                continue
            area = cur[i]["final_area"]
            if cfg.max_per_area and per_area.get(area, 0) >= cfg.max_per_area:
                continue
            per_area[area] = per_area.get(area, 0) + 1
            picked.append(cur[i])
        return picked[::-1] if cfg.order == "similar_last" else picked


def make_arm_e(provider: ModelProvider, prompt: PromptSpec, cfg: RetrievalConfig) -> LLMClassifier:
    return LLMClassifier(provider, prompt, cfg.example_chars, examples_fn=ConfigRetriever(cfg))
