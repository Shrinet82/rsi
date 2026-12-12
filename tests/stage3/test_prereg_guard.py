import hashlib
import os
import subprocess

import pytest
import yaml

from rsi.config import REPO_ROOT
from rsi.sim.runner import FREEZE_TAG, FreezeError, HASHED_FILES, check_freeze, main

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=ENV)


@pytest.fixture
def frozen(tmp_path):
    """A scratch repository with config, the hashed data files and a matching prereg.yaml, committed and tagged."""
    for p in (REPO_ROOT / "config").glob("*.yaml"):
        (tmp_path / "config").mkdir(exist_ok=True)
        (tmp_path / "config" / p.name).write_bytes(p.read_bytes())
    for rel in HASHED_FILES.values():
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((REPO_ROOT / rel).read_bytes() if (REPO_ROOT / rel).exists() else b"x")
    path = tmp_path / "config" / "prereg.yaml"
    data = yaml.safe_load(path.read_text())
    for key, rel in HASHED_FILES.items():
        data[key] = hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest()
    path.write_text(yaml.safe_dump(data))
    (tmp_path / ".gitignore").write_text("data/tickets.jsonl\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "freeze")
    git(tmp_path, "tag", FREEZE_TAG)
    return tmp_path


def ok(repo, **kw):
    args = dict(experiment_id="headline", provider="bedrock", flags=[], seeds=[1, 2, 3, 4, 5])
    check_freeze(repo, **{**args, **kw})


def test_a_clean_tagged_tree_passes(frozen):
    ok(frozen)


@pytest.mark.parametrize("flag", ["--set", "--weeks", "--drift-week", "--profile", "--dataset", "--fake-accuracy", "--inject-adversarial", "--reset"])
def test_every_override_flag_is_refused_for_primary_seeds(frozen, flag):
    with pytest.raises(FreezeError, match=flag):
        ok(frozen, flags=[flag])


def test_wrong_experiment_id_and_the_fake_provider_are_refused(frozen):
    with pytest.raises(FreezeError, match="headline"):
        ok(frozen, experiment_id="pilot")
    with pytest.raises(FreezeError, match="real provider"):
        ok(frozen, provider="fake")


def test_an_untagged_commit_and_a_tree_with_tracked_changes_are_refused(frozen):
    (frozen / "design.md").write_text("later change")
    git(frozen, "add", "-A")
    git(frozen, "commit", "-q", "-m", "after the tag")
    with pytest.raises(FreezeError, match="not the tag"):
        ok(frozen)
    git(frozen, "tag", "-f", FREEZE_TAG)
    ok(frozen)
    (frozen / "config" / "gate.yaml").write_text((frozen / "config" / "gate.yaml").read_text() + "\n# edit\n")
    with pytest.raises(FreezeError, match="tracked changes"):
        ok(frozen)


def test_a_changed_frozen_data_file_is_refused(frozen):
    (frozen / "data" / "tickets.jsonl").write_text("a different dataset")  # git-ignored, so only the hash can catch it
    with pytest.raises(FreezeError, match="dataset_sha256"):
        ok(frozen)


def test_development_seeds_are_exempt_from_everything(tmp_path):
    for p in (REPO_ROOT / "config").glob("*.yaml"):
        (tmp_path / "config").mkdir(exist_ok=True)
        (tmp_path / "config" / p.name).write_bytes(p.read_bytes())
    check_freeze(tmp_path, "pilot", "fake", ["--set", "--weeks", "--reset"], [101, 102])  # no git repo, no tag, flags: still fine


def test_the_command_line_refuses_primary_seeds_with_exit_code_3(capsys):
    assert main(["--seeds", "1", "--provider", "fake"]) == 3
    assert "refused" in capsys.readouterr().err
