"""Arm B: the baseline prompt plus the most similar current corrected tickets in every request."""
from __future__ import annotations

import threading

from sklearn.feature_extraction.text import TfidfVectorizer

from rsi.interfaces import ClassifyContext, ModelProvider, PromptSpec
from rsi.triage.core import LLMClassifier


class Retriever:
    """Top-k labels by TF-IDF cosine (1 to 2 grams, sublinear tf, fit on the current labels), ties by label id."""

    def __init__(self, k: int):
        self.k = k
        self._lock = threading.Lock()
        self._key: tuple | None = None
        self._vec: TfidfVectorizer | None = None
        self._matrix = None
        self._labels: list[dict] = []

    def __call__(self, text: str, ctx: ClassifyContext) -> list[dict]:
        labels = ctx.labels_view() if ctx.labels_view else []
        labels = [lab for lab in labels if lab["text"] != text]  # never retrieve the message itself
        if not labels:
            return []
        with self._lock:
            key = tuple(lab["label_id"] for lab in labels)
            if key != self._key:
                vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
                try:
                    self._matrix = vec.fit_transform([lab["text"] for lab in labels])
                    self._vec = vec
                except ValueError:  # no usable words in any label: similarity is undefined, fall back to label order
                    self._vec, self._matrix = None, None
                self._labels, self._key = labels, key
            vec, matrix, cur = self._vec, self._matrix, self._labels
            if vec is None or matrix is None:
                sims = [0.0] * len(cur)
            else:
                sims = (vec.transform([text]) @ matrix.T).toarray()[0]
        order = sorted(range(len(cur)), key=lambda i: (-sims[i], cur[i]["label_id"]))
        return [cur[i] for i in order[: self.k]]


def make_arm_b(provider: ModelProvider, baseline: PromptSpec, k: int, example_chars: int) -> LLMClassifier:
    """The core classifier (so B shares its retry and `needs_human` rules) with retrieved examples."""
    return LLMClassifier(provider, baseline, example_chars, examples_fn=Retriever(k))
