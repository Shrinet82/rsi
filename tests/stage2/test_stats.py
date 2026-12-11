import numpy as np

from rsi.experiment.stats import paired_bootstrap


def test_all_positive_gives_the_minimum_p():
    r = paired_bootstrap([[1.0] * 40], resamples=1000, seed=1)
    assert r.p == 1 / 1001 and r.mean == 1.0 and r.low == r.high == 1.0


def test_all_zero_gives_p_one():
    r = paired_bootstrap([[0.0] * 40], resamples=1000, seed=1)
    assert r.p == 1.0 and r.mean == 0.0


def test_same_seed_same_result():
    g = [[1, -1, 0, 1, 1, 0, -1, 1] * 5]
    assert paired_bootstrap(g, 2000, 7) == paired_bootstrap(g, 2000, 7)


def test_known_fixture_p_is_stable():
    # 18 wins, 6 losses, 96 ties: clearly positive, p well below 0.05
    diffs = [1.0] * 18 + [-1.0] * 6 + [0.0] * 96
    r = paired_bootstrap([diffs], 2000, 7)
    assert r.mean == (18 - 6) / 120 and r.p < 0.05 and r.low > 0


def test_borderline_fixture_fails_to_reach_significance():
    diffs = [1.0] * 20 + [-1.0] * 14 + [0.0] * 86
    assert paired_bootstrap([diffs], 2000, 7).p > 0.05


def test_grouped_resampling_keeps_group_sizes_and_pools():
    a, b = [1.0] * 10, [-1.0] * 30
    r = paired_bootstrap([a, b], 2000, 3)
    assert r.mean == (10 - 30) / 40 and r.p == 1.0 and r.high < 0


def test_interval_brackets_the_mean():
    rng = np.random.default_rng(0)
    diffs = rng.choice([-1.0, 0.0, 1.0], size=300, p=[0.2, 0.5, 0.3]).tolist()
    r = paired_bootstrap([diffs], 4000, 11)
    assert r.low <= r.mean <= r.high


def test_empty_input_is_neutral():
    assert paired_bootstrap([[]], 100, 1).p == 1.0
