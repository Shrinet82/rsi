"""Stage 0 spike (Q4 counts, Q6): is the task learnable, and what do the labels look like?

TF-IDF plus logistic regression on policy-version-1 labels (75/25 split), the majority-class floor,
a learning curve at 50/100/500 training labels, and the area and priority marginals.
"""
from __future__ import annotations

import collections
import json
import random

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from common import ROOT, load_jsonl, load_yaml, policy_truth


def fit_predict(train, test):
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)
    xtr = vec.fit_transform([r["text"] for r in train])
    xte = vec.transform([r["text"] for r in test])
    preds = {}
    for field in ("area", "priority"):
        ytr = [r[field] for r in train]
        if len(set(ytr)) == 1:
            preds[field] = [ytr[0]] * len(test)
            continue
        clf = LogisticRegression(C=1.0, max_iter=1000)
        clf.fit(xtr, ytr)
        preds[field] = list(clf.predict(xte))
    return preds


def joint(test, preds):
    return sum(1 for i, r in enumerate(test) if preds["area"][i] == r["area"] and preds["priority"][i] == r["priority"]) / len(test)


def main() -> None:
    tickets = load_jsonl(ROOT / "data/tickets.jsonl")
    t1 = policy_truth(load_yaml("policy_v1.yaml"))
    t2 = policy_truth(load_yaml("policy_v2.yaml"))
    rows = []
    for t in tickets:
        tr = t1(t["component"], t["severity"])
        if tr is None:
            continue
        rows.append({**t, "area": tr[0], "priority": tr[1], "area_v2": t2(t["component"], t["severity"])[0]})
    rng = random.Random(7)
    rng.shuffle(rows)
    cut = int(len(rows) * 0.75)
    train, test = rows[:cut], rows[cut:]
    report: dict = {"n": len(rows), "train": len(train), "test": len(test)}
    report["area_counts_v1"] = dict(collections.Counter(r["area"] for r in rows).most_common())
    report["area_counts_v2"] = dict(collections.Counter(r["area_v2"] for r in rows).most_common())
    report["priority_marginal"] = dict(collections.Counter(r["priority"] for r in rows).most_common())
    report["severity_values"] = dict(collections.Counter(r["severity"] for r in rows).most_common())

    # floor: always the most common (area, priority) pair of the training set
    pair = collections.Counter((r["area"], r["priority"]) for r in train).most_common(1)[0][0]
    report["majority_floor_joint"] = sum(1 for r in test if (r["area"], r["priority"]) == pair) / len(test)
    p = fit_predict(train, test)
    report["tfidf_joint_full"] = joint(test, p)
    report["tfidf_area_acc"] = sum(p["area"][i] == r["area"] for i, r in enumerate(test)) / len(test)
    report["tfidf_priority_acc"] = sum(p["priority"][i] == r["priority"] for i, r in enumerate(test)) / len(test)
    prio_major = collections.Counter(r["priority"] for r in train).most_common(1)[0][0]
    report["priority_majority_acc"] = sum(r["priority"] == prio_major for r in test) / len(test)
    curve = {}
    for n in (50, 100, 500):
        pp = fit_predict(train[:n], test)
        curve[n] = joint(test, pp)
    report["learning_curve_joint"] = curve
    (ROOT / "data/raw/learnability.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
