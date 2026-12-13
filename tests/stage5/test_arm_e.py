import json
import sqlite3

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.providers.fake import FakeProvider
from rsi.sim import runner as runner_mod
from rsi.sim.runner import Runner

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"
OV = {"trigger_min_labels": 5, "trigger_min_gap_weeks": 1}


@pytest.fixture
def repo(repo_root):
    rel = "prompts/templates/proposer_retrieval.md"
    (repo_root / rel).write_bytes((REPO_ROOT / rel).read_bytes())
    return repo_root


def run(repo, arms=("B", "E"), seed=101, exp="explore-t", **ov):
    cfg = load_config(profile="small", overrides={**OV, **ov})
    return Runner(cfg, exp, "fake", FIX, 0.55, root=repo).run_seed(seed, list(arms))


def db(repo, arm="E", seed=101, exp="explore-t"):
    c = sqlite3.connect(repo / "runs" / exp / f"{arm}_{seed}" / "rsi.db")
    c.row_factory = sqlite3.Row
    return c


def test_without_a_promotion_arm_e_decides_exactly_like_arm_b(repo):
    assert run(repo, e_gate_min_gain=101)["status"] == "done"  # no change can gain 101 points: every attempt is rejected
    e = db(repo)
    assert e.execute("SELECT COUNT(*) FROM improvement_runs").fetchone()[0] >= 1
    assert {r[0] for r in e.execute("SELECT status FROM promotions")} == {"rejected"}
    q = "SELECT message_id, is_ticket, area, priority, example_ids FROM decisions ORDER BY message_id"
    assert [tuple(r) for r in e.execute(q)] == [tuple(r) for r in db(repo, "B").execute(q)]


def test_an_attempt_scores_rank_and_judge_sets_writes_candidates_and_the_archive_and_consumes_labels(repo):
    run(repo, ("E",))
    c = db(repo)
    run_id, labels_in = c.execute("SELECT run_id, labels_in_input FROM improvement_runs ORDER BY attempt").fetchone()
    root = repo / "runs/explore-t/E_101"
    assert sorted(p.name for p in (root / "quarantine" / run_id).iterdir()) == ["c1.json", "c2.json", "c3.json"]
    cands = [json.loads((root / "quarantine" / run_id / f"c{i}.json").read_text()) for i in (1, 2, 3)]
    assert len({json.dumps(x, sort_keys=True) for x in cands}) == 3
    rank = {r[0] for r in c.execute("SELECT message_id FROM scores WHERE set_name=?", (f"e_rank_{run_id}",))}
    judge = {r[0] for r in c.execute("SELECT message_id FROM scores WHERE set_name=?", (f"e_judge_{run_id}",))}
    stored = {k: {json.loads(x)["message_id"] for x in (repo / f"data/sets/explore-t/101/{k}.jsonl").read_text().splitlines()}
              for k in ("e_rank", "e_judge")}
    assert rank == stored["e_rank"] and judge <= stored["e_judge"]
    archive = [json.loads(x) for x in (root / "inputs" / "e_archive.jsonl").read_text().splitlines()]
    assert len(archive) >= 4 and archive[0]["run_id"] == run_id
    assert labels_in and c.execute("SELECT COUNT(*) FROM label_uses WHERE run_id=?", (run_id,)).fetchone()[0] == labels_in


def test_explore_runs_reuse_the_headline_sets_so_streams_and_audits_match(repo):
    run(repo, ("E",))
    assert (repo / "data/sets/headline/101/stream.jsonl").exists()
    assert not (repo / "data/sets/explore-t/101/stream.jsonl").exists()


class NoExamplesWin(FakeProvider):
    """On gate sets, answers correctly whenever the request carries no retrieved examples: settings with k = 0 should win."""

    def complete(self, request):
        if request.caller == "gate" and "Example message" not in request.system:
            saved = self.accuracy
            self.accuracy = 1.0
            try:
                return super().complete(request)
            finally:
                self.accuracy = saved
        return super().complete(request)


def test_a_better_setting_is_promoted_as_a_new_bundle_with_the_unchanged_prompt(repo, monkeypatch):
    monkeypatch.setattr(runner_mod, "FakeProvider", NoExamplesWin)
    monkeypatch.setattr(runner_mod, "propose_settings", lambda *a, **k: [{"k": 0}])
    run(repo, ("E",))
    c = db(repo)
    row = c.execute("SELECT * FROM promotions WHERE status='promoted'").fetchone()
    assert row is not None and row["to_bundle"] == "0002"
    b = repo / "runs/explore-t/E_101/prompts/bundles"
    assert json.loads((b / "0002/retrieval.json").read_text())["k"] == 0
    assert (b / "0002/prompt.md").read_text() == (b / "0001/prompt.md").read_text()
    assert json.loads((b / "0002/meta.json").read_text())["variant"] == "retrieval"
    assert {r[0] for r in c.execute("SELECT prompt_ref FROM decisions")} == {"0001", "0002"}
    later = c.execute("SELECT example_ids FROM decisions WHERE prompt_ref='0002'").fetchall()
    assert later and all(json.loads(r[0]) == [] for r in later)
