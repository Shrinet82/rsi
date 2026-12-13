import pytest

from rsi.config import load_config
from rsi.db import init_episode_db, insert, log
from rsi.experiment.explore_e import compare

IDS = [f"m{i}" for i in range(10)]


def episode(path, arm, seed, correct, status="done"):
    """An episode database with a complete post-drift audit read: the first `correct` of 10 items right."""
    path.mkdir(parents=True)
    c = init_episode_db(path / "rsi.db")
    insert(c, "episodes", episode_id=f"x_{arm}_{seed}", experiment_id="x", arm=arm, seed=seed, status=status, sim_position=None,
           dataset_hash="h", git_commit=None, model="m", provider_version="v")
    for i, m in enumerate(IDS):
        ok = int(i < correct)
        insert(c, "scores", kind="audit", set_name="audit_post", prompt_ref="0001", run_id=None, message_id=m, policy_version=2,
               is_chatter=0, truth_area="a", truth_priority="P2", truth_owner=None, pred_is_ticket=1, pred_area="a" if ok else "b",
               pred_priority="P2", pred_owner=None, needs_human=0, area_ok=ok, priority_ok=1, owner_ok=None, joint_ok=ok,
               false_positive=0, sim_time="2027-04-28T00:00:00")
    log(c, "audit_reader", "audit_complete", "audit_post", "2027-04-28T00:00:00")
    c.commit()
    c.close()


@pytest.fixture
def cfg():
    return load_config(overrides={"audit_size": 10})


def test_e_is_compared_per_seed_on_the_same_audit_items_with_the_headline_bootstrap(tmp_path, cfg):
    for s in range(1, 6):
        for arm, n in (("A", 3), ("B", 4), ("C", 4), ("D", 2)):
            episode(tmp_path / "headline" / f"{arm}_{s}", arm, s, n)
        episode(tmp_path / "explore" / f"E_{s}", "E", s, 6 if s < 5 else 4)
    out = compare(tmp_path / "explore", tmp_path / "headline", cfg)
    assert out["n"] == 5 and out["incomplete"] == []
    assert out["per_seed"][0]["E-B"] == pytest.approx(20.0) and out["per_seed"][4]["E-B"] == pytest.approx(0.0)
    vb = out["vs"]["B"]
    assert vb["mean_points"] == pytest.approx(16.0) and vb["seeds_better"] == 4 and vb["seeds_worse"] == 0
    assert vb["p_better"] < 0.05 and vb["ci"][0] <= 16.0 <= vb["ci"][1]
    assert compare(tmp_path / "explore", tmp_path / "headline", cfg) == out  # fixed bootstrap seed


def test_an_unfinished_e_or_headline_episode_is_listed_and_left_out(tmp_path, cfg):
    for s in range(1, 6):
        for arm in "ABCD":
            if not (arm == "C" and s == 2):
                episode(tmp_path / "headline" / f"{arm}_{s}", arm, s, 3)
        episode(tmp_path / "explore" / f"E_{s}", "E", s, 5, status="paused" if s == 3 else "done")
    out = compare(tmp_path / "explore", tmp_path / "headline", cfg)
    assert out["n"] == 3 and {x["seed"] for x in out["incomplete"]} == {2, 3}
