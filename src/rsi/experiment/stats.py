"""The only paired-bootstrap implementation, used by the promotion gate and the headline verdict."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class BootstrapResult:
    mean: float  # mean paired difference (in the units of the input, e.g. fraction of items)
    p: float  # one-sided: probability-like value that the true mean is not above zero
    low: float  # 95% percentile interval of the resampled mean
    high: float


def paired_bootstrap(groups: Sequence[Sequence[float]], resamples: int, seed: int) -> BootstrapResult:
    """Resample each group's paired differences with replacement (same size) and pool them.

    `groups` holds one list of per-item differences in {-1, 0, +1} per seed (the gate passes a single group).
    p = (1 + count(resampled mean <= 0)) / (resamples + 1), one-sided for "better".
    """
    arrays = [np.asarray(g, dtype=float) for g in groups if len(g) > 0]
    if not arrays:
        return BootstrapResult(0.0, 1.0, 0.0, 0.0)
    rng = np.random.default_rng(seed)
    total = sum(len(a) for a in arrays)
    sums = np.zeros(resamples)
    for a in arrays:
        idx = rng.integers(0, len(a), size=(resamples, len(a)))
        sums += a[idx].sum(axis=1)
    means = sums / total
    p = (1 + int((means <= 0).sum())) / (resamples + 1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    observed = float(np.concatenate(arrays).mean())
    return BootstrapResult(observed, p, float(lo), float(hi))
