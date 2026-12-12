import json

import pytest

from rsi.config import load_config
from rsi.db import Tx, init_episode_db, insert
from rsi.experiment.headline import evaluate, main, pass_probability, per_seed_differences, seeds_needed

N = 40  # audit items per seed in these fixtures
CFG = load_config(overrides={"audit_size": N, "bootstrap_resamples": 2000})


def episode(root, arm, seed, flags, status="done", complete=True):
    d = root / f"{arm}_{seed}"
    d.mkdir(parents=True)
    c = init_episode_db(d / "rsi.db")
    with Tx(c):
        insert(c, "episodes", episode_id=f"h_{arm}_{seed}", experiment_id="h", arm=arm, seed=seed, status=status)
        for i, ok in enumerate(flags):
            insert(c, "scores", kind="audit", set_name="audit_post", prompt_ref="0001", message_id=f"q{seed}_{i}", policy_version=2,
                   is_chatter=0, needs_human=0, joint_ok=ok, sim_time="t")
        if complete:
            insert(c, "audit_log", at="now", actor="x", action="audit_complete", detail="audit_post")
    c.close()


def build(root, extra_c, seeds=(1, 2, 3, 4, 5), failing=()):
    """A and B get the first 20 items right in every seed; C gets `extra_c[seed]` more items right."""
    base = [1] * 20 + [0] * 20
    for s in seeds:
        c = list(base)
        for i in range(extra_c.get(s, 0)):
            c[20 + i] = 1
        for arm, flags in (("A", base), ("B", base), ("C", c)):
            episode(root, arm, s, flags, status="failed" if (arm, s) in failing else "done")


def test_seed_threshold_uses_exact_arithmetic():
    assert [seeds_needed(n, 0.8) for n in (4, 5, 10, 3)] == [4, 4, 8, 3]


def test_a_clear_win_on_every_seed_passes(tmp_path):
    build(tmp_path, {s: 3 for s in range(1, 6)})  # +7.5 points on every seed
    v = evaluate(tmp_path, CFG)
    assert v.verdict == "pass" and v.n == 5 and v.seeds_better == 5 and v.seeds_needed == 4
    assert v.mean_gain_vs_a == pytest.approx(7.5) and v.p_vs_a < 0.05 and v.ci_vs_a[0] > 0
    assert all(v.conditions.values())


def test_a_big_win_on_only_three_of_five_seeds_fails_on_the_seed_fraction(tmp_path):
    build(tmp_path, {1: 4, 2: 4, 3: 4})  # +10 points on three seeds, nothing on two: mean gain 6
    v = evaluate(tmp_path, CFG)
    assert v.verdict == "fail" and v.seeds_better == 3
    assert v.conditions == {"mean_gain": True, "significant": True, "seed_fraction": False}


def test_a_mean_gain_below_the_minimum_fails(tmp_path):
    build(tmp_path, {s: 1 for s in range(1, 6)})  # +2.5 points
    v = evaluate(tmp_path, CFG)
    assert v.verdict == "fail" and v.conditions["mean_gain"] is False


def test_fewer_than_the_minimum_complete_seeds_is_not_testable(tmp_path):
    build(tmp_path, {1: 3, 2: 3, 3: 3}, seeds=(1, 2, 3))
    v = evaluate(tmp_path, CFG)
    assert v.verdict == "not_testable" and v.n == 3 and {x["seed"] for x in v.incomplete} == {4, 5}


def test_an_incomplete_seed_is_excluded_and_listed_never_silently_dropped(tmp_path):
    build(tmp_path, {s: 3 for s in range(1, 6)}, failing={("C", 5)})
    v = evaluate(tmp_path, CFG)
    assert v.n == 4 and v.incomplete == [{"seed": 5, "reason": "C_5 is failed"}]
    assert v.verdict == "pass" and v.seeds_needed == 4


def test_a_missing_post_drift_audit_read_makes_the_seed_incomplete(tmp_path):
    build(tmp_path, {s: 3 for s in range(1, 5)}, seeds=(1, 2, 3, 4))
    for arm in "ABC":
        episode(tmp_path, arm, 5, [1] * 20 + [0] * 20, complete=False)
    v = evaluate(tmp_path, CFG)
    assert v.n == 4 and "no complete post-drift audit read" in v.incomplete[0]["reason"]


def test_the_bootstrap_is_reproducible(tmp_path):
    build(tmp_path, {s: 2 for s in range(1, 6)})
    assert evaluate(tmp_path, CFG) == evaluate(tmp_path, CFG)


def test_pass_probability_is_deterministic_and_sensible():
    cfg = load_config()
    strong = pass_probability([8.0, 9.0, 7.0], [8.0, 9.5, 7.5], cfg)
    assert strong == pass_probability([8.0, 9.0, 7.0], [8.0, 9.5, 7.5], cfg) and strong > 0.9
    assert pass_probability([0.0, 1.0, -1.0], [0.0, 1.0, -1.0], cfg) < 0.05
    assert pass_probability([5.0], [5.0], cfg) is None  # one pilot seed has no spread


def test_cli_prints_the_verdict_as_json(tmp_path, capsys):
    assert main(["--runs-dir", str(tmp_path)]) == 0  # an empty directory: no seed is complete
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "not_testable" and out["n"] == 0 and len(out["incomplete"]) == 5


def test_pilot_differences_work_for_development_seeds_and_feed_the_probability(tmp_path, capsys):
    build(tmp_path, {101: 3, 102: 4, 103: 2}, seeds=(101, 102, 103))
    va, vb = per_seed_differences(tmp_path, [101, 102, 103, 104], N)
    assert va == pytest.approx([7.5, 10.0, 5.0]) and vb == pytest.approx(va)  # seed 104 does not exist and is skipped
    assert 0.0 <= pass_probability(va, vb, CFG) <= 1.0
    assert main(["--runs-dir", str(tmp_path), "--pilot-seeds", "101,102,103"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"vs_a": [], "vs_b": [], "pass_probability": None}  # the CLI uses the real audit_size (150), so these 40-item seeds are incomplete
