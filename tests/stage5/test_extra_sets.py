import json
import random

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.sim import sets
from rsi.sim.tickets import load_dataset

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"


@pytest.fixture
def setup(tmp_path):
    cfg = load_config(profile="small")
    tickets = load_dataset(FIX)
    base = sets.ensure_sets(tickets, cfg, 101, "headline", "h", tmp_path)
    return cfg, tickets, base, tmp_path


def test_rank_and_judge_sets_have_the_configured_sizes_and_share_no_ticket_with_the_base_sets_or_the_audit_block(setup):
    cfg, tickets, base, out = setup
    extra = sets.ensure_extra_sets(tickets, cfg, 101, base, "explore-e", "h", out)
    assert len(extra["e_rank"]) == cfg.e_rank_size and len(extra["e_judge"]) == cfg.e_judge_size
    ids = [t["message_id"] for rows in extra.values() for t in rows]
    assert len(ids) == len(set(ids))
    assert not set(ids) & {t["message_id"] for rows in base.sets.values() for t in rows}
    order = list(range(len(tickets)))
    random.Random(cfg.audit_global_seed).shuffle(order)
    reserved = {tickets[i]["message_id"] for i in order[: cfg.seeds_primary * 2 * cfg.audit_size]}
    assert not set(ids) & reserved


def test_sets_are_stored_once_reused_and_a_changed_parameter_is_refused(setup):
    cfg, tickets, base, out = setup
    first = sets.ensure_extra_sets(tickets, cfg, 101, base, "explore-e", "h", out)
    manifest = out / "explore-e" / "101" / "manifest_e.json"
    assert json.loads(manifest.read_text())["params"]["e_judge_size"] == cfg.e_judge_size
    assert sets.ensure_extra_sets(tickets, cfg, 101, base, "explore-e", "h", out) == first
    bigger = load_config(profile="small", overrides={"e_judge_size": cfg.e_judge_size + 1})
    with pytest.raises(sets.ManifestMismatch):
        sets.ensure_extra_sets(tickets, bigger, 101, base, "explore-e", "h", out)


def test_draw_depends_on_the_seed(setup):
    cfg, tickets, base, out = setup
    a = sets.ensure_extra_sets(tickets, cfg, 101, base, "x1", "h", out)
    base2 = sets.ensure_sets(tickets, cfg, 102, "headline", "h", out)
    b = sets.ensure_extra_sets(tickets, cfg, 102, base2, "x1", "h", out)
    assert [t["message_id"] for t in a["e_judge"]] != [t["message_id"] for t in b["e_judge"]]


def test_extra_sets_can_share_a_folder_with_the_base_sets_of_the_same_experiment(setup):
    cfg, tickets, _, out = setup
    base = sets.ensure_sets(tickets, cfg, 101, "dev", "h", out)
    first = sets.ensure_extra_sets(tickets, cfg, 101, base, "dev", "h", out)
    assert sets.ensure_sets(tickets, cfg, 101, "dev", "h", out).sets == base.sets
    assert sets.ensure_extra_sets(tickets, cfg, 101, base, "dev", "h", out) == first
