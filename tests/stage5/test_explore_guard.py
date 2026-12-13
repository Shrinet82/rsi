import hashlib
import os
import subprocess

import pytest
import yaml

from rsi.config import REPO_ROOT
from rsi.sim.runner import FREEZE_TAG, FreezeError, HASHED_FILES, check_freeze

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=ENV)


@pytest.fixture
def committed(tmp_path):
    """A scratch repository with config and the hashed data files matching prereg.yaml, committed but not tagged."""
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
    git(tmp_path, "commit", "-q", "-m", "after the headline")
    return tmp_path


def test_arm_e_alone_under_an_explore_id_runs_on_primary_seeds_from_a_clean_untagged_commit(committed):
    check_freeze(committed, "explore-e", "bedrock", [], [1, 2, 3, 4, 5], ["E"])


@pytest.mark.parametrize("arms", [["A"], ["E", "B"], ["C"], None])
def test_an_explore_id_refuses_any_other_arm_on_primary_seeds(committed, arms):
    with pytest.raises(FreezeError, match="arm E alone"):
        check_freeze(committed, "explore-e", "bedrock", [], [1], arms)


def test_an_explore_run_still_needs_a_real_provider_no_flags_a_clean_tree_and_matching_hashes(committed):
    with pytest.raises(FreezeError, match="real provider"):
        check_freeze(committed, "explore-e", "fake", [], [1], ["E"])
    with pytest.raises(FreezeError, match="override flags"):
        check_freeze(committed, "explore-e", "bedrock", ["--set"], [1], ["E"])
    (committed / "data" / "policy_v1.yaml").write_text("changed")
    with pytest.raises(FreezeError, match="tracked changes") as e:
        check_freeze(committed, "explore-e", "bedrock", [], [1], ["E"])
    assert "policy_v1.yaml does not match" in str(e.value)


def test_arm_e_never_runs_under_headline_and_other_ids_still_need_headline(committed):
    git(committed, "tag", FREEZE_TAG)
    with pytest.raises(FreezeError, match="never runs under headline"):
        check_freeze(committed, "headline", "bedrock", [], [1], ["A", "E"])
    with pytest.raises(FreezeError, match="need --experiment-id headline"):
        check_freeze(committed, "explore2", "bedrock", [], [1], ["E"])
    check_freeze(committed, "headline", "bedrock", [], [1], ["A", "B", "C", "D"])
    check_freeze(committed, "anything", "fake", ["--set"], [101], ["E", "A"])  # development seeds are never guarded
