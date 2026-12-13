import hashlib
import os
import subprocess

import pytest
import yaml

from rsi.config import REPO_ROOT, load_config
from rsi.db import init_episode_db, insert, log
from rsi.experiment import hybrid as hv
from rsi.sim.runner import HASHED_FILES, HYBRID_TAG, FreezeError, check_freeze

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=ENV)


@pytest.fixture
def tagged(tmp_path):
    for p in (REPO_ROOT / "config").glob("*.yaml"):
        (tmp_path / "config").mkdir(exist_ok=True)
        (tmp_path / "config" / p.name).write_bytes(p.read_bytes())
    for rel in HASHED_FILES.values():
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"frozen " + rel.encode())
    path = tmp_path / "config" / "prereg.yaml"
    data = yaml.safe_load(path.read_text())
    for key, rel in HASHED_FILES.items():
        data[key] = hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest()
    path.write_text(yaml.safe_dump(data))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "freeze 2")
    git(tmp_path, "tag", HYBRID_TAG)
    return tmp_path


def test_hybrid_runs_b_d_h_with_the_long_profile_from_its_own_tag(tagged):
    check_freeze(tagged, "hybrid", "bedrock", ["--profile"], [1, 2, 3, 4, 5], ["B", "D", "H"], "long")


@pytest.mark.parametrize("arms,profile,flags,provider,match", [
    (["A", "H"], "long", ["--profile"], "bedrock", "only arms B, D and H"),
    (["H"], None, [], "bedrock", "needs --profile long"),
    (["H"], "small", ["--profile"], "bedrock", "needs --profile long"),
    (["H"], "long", ["--profile", "--set"], "bedrock", "override flags"),
    (["H"], "long", ["--profile"], "fake", "real provider"),
])
def test_hybrid_refusals(tagged, arms, profile, flags, provider, match):
    with pytest.raises(FreezeError, match=match):
        check_freeze(tagged, "hybrid", provider, flags, [1], arms, profile)


def test_hybrid_refuses_the_headline_tag_and_the_headline_refuses_the_long_profile(tagged):
    git(tagged, "tag", "-d", HYBRID_TAG)
    git(tagged, "tag", "prereg-v1")
    with pytest.raises(FreezeError, match="not the tag prereg-v2"):
        check_freeze(tagged, "hybrid", "bedrock", ["--profile"], [1], ["H"], "long")
    with pytest.raises(FreezeError, match="override flags"):
        check_freeze(tagged, "headline", "bedrock", ["--profile"], [1], ["B"], "long")


IDS = [f"m{i}" for i in range(10)]


def episode(path, arm, seed, correct, stream=()):
    path.mkdir(parents=True)
    c = init_episode_db(path / "rsi.db")
    insert(c, "episodes", episode_id=f"x_{arm}_{seed}", experiment_id="x", arm=arm, seed=seed, status="done", sim_position=None,
           dataset_hash="h", git_commit=None, model="m", provider_version="v")
    rows = [("audit", "audit_post", m, int(i < correct), "2027-11-01T00:00:00") for i, m in enumerate(IDS)]
    rows += [("stream", "stream", f"s{i}", ok, t) for i, (t, ok) in enumerate(stream)]
    for kind, set_name, m, ok, t in rows:
        insert(c, "scores", kind=kind, set_name=set_name, prompt_ref="0001", run_id=None, message_id=m, policy_version=2, is_chatter=0,
               truth_area="a", truth_priority="P2", truth_owner=None, pred_is_ticket=1, pred_area="a", pred_priority="P2",
               pred_owner=None, needs_human=0, area_ok=ok, priority_ok=1, owner_ok=None, joint_ok=ok, false_positive=0, sim_time=t)
    log(c, "audit_reader", "audit_complete", "audit_post", "2027-11-01T00:00:00")
    c.commit()
    c.close()


def test_verdict_passes_when_h_beats_b_enough_on_enough_seeds_and_fails_otherwise(tmp_path):
    cfg = load_config(profile="long", overrides={"audit_size": 10})
    for s in range(1, 6):
        episode(tmp_path / "pass" / f"B_{s}", "B", s, 3)
        episode(tmp_path / "pass" / f"H_{s}", "H", s, 6)
        episode(tmp_path / "fail" / f"B_{s}", "B", s, 3)
        episode(tmp_path / "fail" / f"H_{s}", "H", s, 6 if s < 3 else 3)
    v = hv.verdict(tmp_path / "pass", cfg)
    assert v["verdict"] == "pass" and v["mean_gain_vs_b"] == pytest.approx(30.0) and v["seeds_better"] == 5
    f = hv.verdict(tmp_path / "fail", cfg)
    assert f["verdict"] == "fail" and f["conditions"]["seed_fraction"] is False
    assert hv.verdict(tmp_path / "missing", cfg)["verdict"] == "not_testable"


def test_learning_curve_averages_stream_accuracy_per_five_week_window(tmp_path):
    cfg = load_config(profile="long")
    stream = [("2027-01-05T10:00:00", 0), ("2027-01-06T10:00:00", 1), ("2027-02-15T10:00:00", 1)]
    episode(tmp_path / "B_1", "B", 1, 3, stream)
    curve = hv.learning_curve(tmp_path, cfg, ("B",))["B"]
    assert len(curve) == 9 and curve[0] == pytest.approx(50.0) and curve[1] == pytest.approx(100.0) and curve[2] is None
