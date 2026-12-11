"""Arm D: a no-LLM reference classifier trained on the corrections its own mistakes produce."""
from __future__ import annotations

import hashlib
import threading
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from rsi.interfaces import Classification, ClassifyContext, parse_time


class TfidfClassifier:
    """Retrained at the start of each simulated week on current labels; answers every message as a ticket."""

    def __init__(self, week1_start: str, min_labels: int):
        self.week1_start, self.min_labels = week1_start, min_labels
        self._lock = threading.Lock()
        self._week: int | None = None
        self._state: dict = {}

    def _week_of(self, sim_time: str) -> int:
        return (parse_time(sim_time) - parse_time(self.week1_start)).days // 7 + 1

    def _train(self, labels: list[dict], team) -> dict:
        ids = tuple(sorted(lab["label_id"] for lab in labels))
        ref_hash = hashlib.sha256(",".join(ids).encode()).hexdigest()
        areas = sorted(team.areas)
        common = Counter(lab["final_area"] for lab in labels)
        fallback_area = sorted(common, key=lambda a: (-common[a], a))[0] if common else areas[0]
        state: dict = {"hash": ref_hash, "fallback_area": fallback_area, "model": None}
        if len(labels) >= self.min_labels:
            vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)
            try:
                x = vec.fit_transform([lab["text"] for lab in labels])
            except ValueError:  # every term occurs once: nothing to learn from
                return state
            heads = {}
            for field in ("final_area", "final_priority"):
                y = [lab[field] for lab in labels]
                heads[field] = y[0] if len(set(y)) == 1 else LogisticRegression(C=1.0, max_iter=1000).fit(x, y)
            state["model"] = (vec, heads)
        return state

    def classify(self, message_text: str, context: ClassifyContext) -> Classification:
        week = self._week_of(context.sim_time)
        with self._lock:
            if week != self._week:
                labels = context.labels_view() if context.labels_view else []
                self._state, self._week = self._train(labels, context.team), week
            state = self._state
        if state["model"] is None:
            area, prio = state["fallback_area"], "P3"
        else:
            vec, heads = state["model"]
            x = vec.transform([message_text])
            pick = lambda h: h if isinstance(h, str) else str(h.predict(x)[0])  # noqa: E731
            area, prio = pick(heads["final_area"]), pick(heads["final_priority"])
        return Classification(True, area, prio, False, f"tfidf-w{week}", state["hash"])

