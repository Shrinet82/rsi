"""Arm H: arm B's LLM plus a learner trained on the corrections so far; per field, the learner's answer replaces the
LLM's when its probability reaches that field's threshold. The loop tunes the two thresholds (an exact search)."""
from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, replace
from typing import Sequence

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from rsi.interfaces import Classification, Classifier, ClassifyContext

FILE_NAME = "hybrid.json"
NEVER = 1.01  # a probability never reaches it: the learner is not trusted
GRID = tuple([round(0.5 + 0.05 * i, 2) for i in range(11)] + [NEVER])  # 0.5, 0.55, ..., 1.0, 1.01
FIELDS = ("final_area", "final_priority")


@dataclass(frozen=True)
class HybridSettings:
    tau_area: float = NEVER
    tau_priority: float = NEVER

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_dict(cls, d: dict) -> "HybridSettings":
        def one(v: object) -> float:
            try:
                x = float(v)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return NEVER
            return min(NEVER, max(0.0, x))
        return cls(one(d.get("tau_area", NEVER)), one(d.get("tau_priority", NEVER)))


Prediction = tuple[str | None, float, str | None, float]  # area, its probability, priority, its probability
NO_PREDICTION: Prediction = (None, 0.0, None, 0.0)


class Learner:
    """TF-IDF (1 to 2 grams) and one logistic regression per field, fit on the given labels. Untrained below
    `min_labels` or when a field has a single class (a one-class model would claim certainty)."""

    def __init__(self, min_labels: int, c: float = 4.0):
        self.min_labels, self.c = min_labels, c
        self._lock = threading.Lock()
        self._key: tuple | None = None
        self._model: tuple | None = None

    def fit(self, labels: Sequence[dict]) -> None:
        key = tuple(sorted(lab["label_id"] for lab in labels))
        with self._lock:
            if key == self._key:
                return
            self._key, self._model = key, None
            if len(labels) < self.min_labels or any(len({lab[f] for lab in labels}) < 2 for f in FIELDS):
                return
            vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
            try:
                x = vec.fit_transform([lab["text"] for lab in labels])
            except ValueError:
                return
            heads = {f: LogisticRegression(C=self.c, max_iter=2000).fit(x, [lab[f] for lab in labels]) for f in FIELDS}
            self._model = (vec, heads)

    @property
    def trained(self) -> bool:
        return self._model is not None

    def predict(self, texts: Sequence[str]) -> list[Prediction]:
        with self._lock:
            model = self._model
        if model is None or not texts:
            return [NO_PREDICTION for _ in texts]
        vec, heads = model
        x = vec.transform(list(texts))
        out: list[list] = [[None, 0.0, None, 0.0] for _ in texts]
        for j, f in enumerate(FIELDS):
            probs = heads[f].predict_proba(x)
            classes = heads[f].classes_
            for i, row in enumerate(probs):
                k = int(row.argmax())
                out[i][2 * j], out[i][2 * j + 1] = str(classes[k]), float(row[k])
        return [(a, pa, p, pp) for a, pa, p, pp in out]


def combine(llm_area: str | None, llm_priority: str | None, pred: Prediction, s: HybridSettings,
            areas: Sequence[str] | None = None) -> tuple[str | None, str | None, bool, bool]:
    """(area, priority, area_from_learner, priority_from_learner). The learner's area must be a current area."""
    a, pa, p, pp = pred
    use_a = a is not None and pa >= s.tau_area and (areas is None or a in areas)
    use_p = p is not None and pp >= s.tau_priority
    return (a if use_a else llm_area), (p if use_p else llm_priority), use_a, use_p


def joint_oks(rows: Sequence[dict], preds: Sequence[Prediction], s: HybridSettings, areas: Sequence[str] | None = None) -> list[int]:
    """Joint correctness per scored gate row (the scoring rule: the LLM must call it a ticket, no `needs_human`)."""
    out = []
    for r, pred in zip(rows, preds):
        usable = bool(r["pred_is_ticket"]) and not r["needs_human"]
        area, prio, _, _ = combine(r["pred_area"], r["pred_priority"], pred, s, areas)
        out.append(int(usable and area == r["truth_area"] and prio == r["truth_priority"]))
    return out


def search(rows: Sequence[dict], preds: Sequence[Prediction], areas: Sequence[str] | None = None,
           grid: Sequence[float] = GRID) -> tuple[HybridSettings, float]:
    """The grid pair with the highest accuracy; ties go to the more cautious pair (higher thresholds)."""
    best: tuple[float, float, float] | None = None
    for ta in grid:
        for tp in grid:
            oks = joint_oks(rows, preds, HybridSettings(ta, tp), areas)
            acc = sum(oks) / max(len(oks), 1)
            cand = (acc, ta, tp)
            if best is None or cand > best:
                best = cand
    assert best is not None
    return HybridSettings(best[1], best[2]), best[0]


class HybridClassifier:
    """The LLM always answers (it alone decides chatter and `needs_human`); the learner, refit when the labels change,
    replaces a field when confident. `prompt_hash` records which fields came from the learner."""

    def __init__(self, llm: Classifier, learner: Learner, settings: HybridSettings, ref: str):
        self.llm, self.learner, self.settings, self.ref = llm, learner, settings, ref

    def classify(self, message_text: str, context: ClassifyContext) -> Classification:
        cl = self.llm.classify(message_text, context)
        if cl.needs_human or not cl.is_ticket:
            return replace(cl, prompt_ref=self.ref)
        self.learner.fit(context.labels_view() if context.labels_view else [])
        (pred,) = self.learner.predict([message_text])
        area, prio, ua, up = combine(cl.area, cl.priority, pred, self.settings, list(context.team.areas))
        return replace(cl, area=area, priority=prio, prompt_ref=self.ref, prompt_hash=f"{cl.prompt_hash}|L{int(ua)}{int(up)}")
