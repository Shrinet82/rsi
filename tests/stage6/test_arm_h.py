import json
import sqlite3

from rsi.arms import hybrid as hy
from rsi.config import REPO_ROOT, load_config
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"
OV = {"trigger_min_labels": 5, "trigger_min_gap_weeks": 1, "h_min_labels": 5}


def run(repo, arms=("B", "H"), acc=0.55, **ov):
    cfg = load_config(profile="small", overrides={**OV, **ov})
    return Runner(cfg, "hy", "fake", FIX, acc, root=repo).run_seed(101, list(arms))


def db(repo, arm="H"):
    c = sqlite3.connect(repo / "runs" / "hy" / f"{arm}_101" / "rsi.db")
    c.row_factory = sqlite3.Row
    return c


def test_with_the_learner_never_trusted_arm_h_decides_exactly_like_arm_b(repo_root):
    assert run(repo_root, h_gate_min_gain=101)["status"] == "done"
    q = "SELECT message_id, is_ticket, area, priority, example_ids FROM decisions ORDER BY message_id"
    assert [tuple(r) for r in db(repo_root).execute(q)] == [tuple(r) for r in db(repo_root, "B").execute(q)]
    assert all(r[0].endswith("|L00") for r in db(repo_root).execute("SELECT prompt_hash FROM decisions WHERE is_ticket=1"))
    attempts = db(repo_root).execute("SELECT status, labels_in_input FROM improvement_runs").fetchall()
    assert attempts and {a["status"] for a in attempts} <= {"rejected"} and attempts[0]["labels_in_input"]


def test_an_attempt_scores_the_llm_once_per_set_and_records_the_search(repo_root):
    run(repo_root, ("H",), h_gate_min_gain=101)
    c = db(repo_root)
    run_id = c.execute("SELECT run_id FROM improvement_runs ORDER BY attempt").fetchone()[0]
    refs = {(r[0], r[1]) for r in c.execute("SELECT set_name, prompt_ref FROM scores WHERE run_id=?", (run_id,))}
    assert refs == {(f"h_rank_{run_id}", "llm"), (f"h_judge_{run_id}", "llm")}
    ga = json.loads(c.execute("SELECT gate_a_scores FROM promotions WHERE run_id=?", (run_id,)).fetchone()[0])
    assert {"incumbent", "best", "incumbent_accuracy", "best_accuracy", "labels", "learner_trained"} <= set(ga)


def test_when_the_llm_is_always_wrong_the_gate_promotes_trusting_the_learner(repo_root, monkeypatch):
    search = hy.search  # a few labels give low probabilities: let the grid reach 0 so the learner can be trusted
    monkeypatch.setattr(hy, "search", lambda rows, preds, areas=None: search(rows, preds, areas, grid=(0.0, hy.NEVER)))
    run(repo_root, ("H",), acc=0.0, h_gate_min_gain=1)
    c = db(repo_root)
    row = c.execute("SELECT * FROM promotions WHERE status='promoted' ORDER BY sim_time").fetchone()
    assert row is not None
    s = json.loads((repo_root / f"runs/hy/H_101/prompts/bundles/{row['to_bundle']}/hybrid.json").read_text())
    assert min(s["tau_area"], s["tau_priority"]) <= 1.0
    after = c.execute("SELECT prompt_hash FROM decisions WHERE prompt_ref=? AND is_ticket=1", (row["to_bundle"],)).fetchall()
    assert any(not r[0].endswith("|L00") for r in after)
