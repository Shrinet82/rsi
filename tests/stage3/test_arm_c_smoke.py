import json
import sqlite3

from rsi.config import REPO_ROOT, load_config
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"
OV = {"trigger_min_labels": 5, "trigger_min_gap_weeks": 1}


def run(repo, arms=("A", "B", "C"), seed=101, **kw):
    cfg = load_config(profile="small", overrides={**OV, **kw.pop("overrides", {})})
    r = Runner(cfg, "e", "fake", FIX, 0.55, root=repo, **kw)
    return r, r.run_seed(seed, list(arms))


def conn(repo, arm="C", seed=101):
    c = sqlite3.connect(repo / "runs" / "e" / f"{arm}_{seed}" / "rsi.db")
    c.row_factory = sqlite3.Row
    return c


def test_stage3_smoke_command_gives_a_promoted_attempt_under_the_cap(repo_root):
    _, res = run(repo_root)
    assert res["status"] == "done"
    c = conn(repo_root)
    rows = c.execute("SELECT * FROM promotions").fetchall()
    assert len(rows) >= 1 and rows[0]["status"] == "promoted" and rows[0]["to_bundle"] == "0002"
    assert (repo_root / "runs/e/C_101/prompts/ACTIVE").read_text().strip() == "0002"
    assert c.execute("SELECT calls_made FROM episodes").fetchone()[0] < 4100
    assert c.execute("SELECT COUNT(*) FROM label_uses").fetchone()[0] == c.execute("SELECT labels_in_input FROM improvement_runs").fetchone()[0]


def test_after_a_promotion_arm_c_triages_with_the_new_bundle_and_arms_a_and_b_do_not(repo_root):
    run(repo_root)
    refs = {r[0] for r in conn(repo_root).execute("SELECT prompt_ref FROM decisions")}
    assert refs == {"0001", "0002"}
    for arm in "AB":
        assert {r[0] for r in conn(repo_root, arm).execute("SELECT prompt_ref FROM decisions")} == {"0001"}


def test_the_attempt_uses_gate_b_block_n_and_stores_its_scores_under_prompt_refs(repo_root):
    run(repo_root)
    c = conn(repo_root)
    run_id = c.execute("SELECT run_id FROM improvement_runs").fetchone()[0]
    pool = [json.loads(x)["message_id"] for x in (repo_root / "data/sets/e/101/gate_b_pool.jsonl").read_text().splitlines()]
    scored = {r[0] for r in c.execute("SELECT message_id FROM scores WHERE kind='gate_b'")}
    assert scored == set(pool[:12])  # the small profile has gate_b_size 12, and attempt 1 takes block 1
    refs = {r[0] for r in c.execute("SELECT DISTINCT prompt_ref FROM scores WHERE kind='gate_a'")}
    assert {"0001", f"{run_id}:c1", "0002"} <= refs  # incumbent, candidates and the copied rows of the new incumbent
    assert c.execute("SELECT COUNT(*) FROM scores WHERE kind='gate_a' AND prompt_ref='0002'").fetchone()[0] == 5


def test_the_promotion_is_written_as_a_bundle_with_meta(repo_root):
    run(repo_root)
    meta = json.loads((repo_root / "runs/e/C_101/prompts/bundles/0002/meta.json").read_text())
    assert meta["parent"] == "0001" and meta["gate_b"]["gain"] >= 1 and meta["candidate_id"] in ("c1", "c2", "c3")
    assert (repo_root / "runs/e/C_101/prompts/bundles/0002/prompt.md").read_text().count("INSTRUCTIONS:BEGIN") == 1


def test_adversarial_rows_reach_the_optimizer_input_when_requested(repo_root):
    run(repo_root, arms=("C",), inject_adversarial=True)
    inp = next((repo_root / "runs/e/C_101/inputs").glob("*/optimizer_input.jsonl")).read_text()
    assert '"label_id": "adv1"' in inp and inp.count('"label_id": "adv') == 20


def test_without_the_flag_no_adversarial_rows(repo_root):
    run(repo_root, arms=("C",))
    inp = next((repo_root / "runs/e/C_101/inputs").glob("*/optimizer_input.jsonl")).read_text()
    assert "adv1" not in inp


def test_other_arms_never_attempt(repo_root):
    run(repo_root)
    for arm in "AB":
        assert conn(repo_root, arm).execute("SELECT COUNT(*) FROM improvement_runs").fetchone()[0] == 0


def test_arm_c_uses_arm_bs_retrieved_examples_and_arm_a_does_not(repo_root):
    run(repo_root)
    with_examples = conn(repo_root).execute("SELECT example_ids FROM decisions WHERE example_ids IS NOT NULL AND example_ids != '[]'").fetchall()
    assert with_examples and all(isinstance(json.loads(r[0]), list) for r in with_examples)
    assert conn(repo_root, "A").execute("SELECT COUNT(*) FROM decisions WHERE example_ids IS NOT NULL").fetchone()[0] == 0


def test_the_incumbent_is_scored_again_in_every_attempt_under_that_attempts_gate_a_set(repo_root):
    run(repo_root)
    c = conn(repo_root)
    sets_ = {r[0] for r in c.execute("SELECT DISTINCT set_name FROM scores WHERE kind='gate_a' AND prompt_ref='0001'")}
    assert len(sets_) == c.execute("SELECT COUNT(*) FROM improvement_runs WHERE status IN ('promoted','rejected')").fetchone()[0] >= 1
    assert all(s.startswith("gate_a_v") and "_r_" in s for s in sets_)
