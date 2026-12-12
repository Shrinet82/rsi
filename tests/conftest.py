"""Shared fixtures: temporary episode database, teams, decision builder, the `small` config."""
from __future__ import annotations

from pathlib import Path

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.db import init_episode_db, insert
from rsi.ownership.team import TeamHistory

DRIFT = "2027-02-22T00:00:00"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"


@pytest.fixture
def cfg():
    return load_config(profile="small")


@pytest.fixture
def history():
    return TeamHistory.from_data(REPO_ROOT / "data", DRIFT)


@pytest.fixture
def team(history):
    return history.v1


@pytest.fixture
def conn(tmp_path):
    c = init_episode_db(tmp_path / "rsi.db")
    yield c
    c.close()


@pytest.fixture
def make_decision(conn):
    """Insert a message, a decision and an assignment (set by the bot)."""

    def _make(mid="bz1", text="some text", area="sync", priority="P2", owner="ben", time="2027-01-05T10:00:00", version=1,
              is_ticket=1, needs_human=0):
        insert(conn, "messages", message_id=mid, thread_id=mid, author="reporter", text=text, posted_at=time)
        insert(conn, "decisions", decision_id=f"d_{mid}", message_id=mid, sim_time=time, prompt_ref="0001", prompt_hash="h",
               policy_version=version, is_ticket=is_ticket, area=area, priority=priority, owner=owner, needs_human=needs_human)
        insert(conn, "assignments", message_id=mid, area=area, priority=priority, owner=owner, set_by_actor="bot",
               set_by_rank=0, updated_at=time)
        return mid

    return _make


@pytest.fixture
def small_fixture_path() -> Path:
    return FIXTURE


@pytest.fixture
def repo_root(tmp_path):
    """A scratch copy of the files a Runner reads from its repository root (data, baseline prompt, proposer templates)."""
    for rel in ("data/team_v1.yaml", "data/team_v2.yaml", "data/policy_v1.yaml", "data/policy_v2.yaml", "data/chatter.txt",
                "data/adversarial_tickets.jsonl", "prompts/baseline.md", "prompts/templates/proposer_summarize.md",
                "prompts/templates/proposer_rewrite.md"):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((REPO_ROOT / rel).read_bytes())
    return tmp_path
