"""Offline power test: simulate discordant items with the real bootstrap and the real gate thresholds."""
import numpy as np

from rsi.config import load_config
from rsi.promoter.gate import confirm

CFG = load_config()
TRIALS = 2000


def acceptance(true_gain_points: float, seed: int) -> float:
    n = CFG.gate_b_size
    discordant = round(0.2 * n)
    p_win = 0.5 + (true_gain_points / 100.0) * n / (2 * discordant)
    rng = np.random.default_rng(seed)
    accepted = 0
    for wins in rng.binomial(discordant, p_win, size=TRIALS):
        diffs = [1.0] * int(wins) + [-1.0] * (discordant - int(wins)) + [0.0] * (n - discordant)
        accepted += confirm(diffs, CFG)[0]
    return accepted / TRIALS


def test_a_true_gain_of_eight_points_is_accepted_at_least_half_the_time():
    assert acceptance(8.0, 11) >= 0.50


def test_no_true_difference_is_accepted_at_most_seven_percent():
    assert acceptance(0.0, 12) <= 0.07
