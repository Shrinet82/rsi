import json
import random

import pytest

from rsi.config import REPO_ROOT, load_config
from rsi.db import init_episode_db
from rsi.experiment.audit_reader import AuditReader, AuditRefused, scheduled_day_index
from rsi.sim import sets
from rsi.sim.policy import PolicySet
from rsi.sim.tickets import load_dataset

FIX = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"
DRIFT = "2027-01-18T00:00:00"


def order_ids(tickets, cfg):
    order = list(range(len(tickets)))
    random.Random(cfg.audit_global_seed).shuffle(order)
    return [tickets[i]["message_id"] for i in order]


def test_block_0_keeps_the_headline_params_and_block_1_reads_and_reserves_only_the_next_block():
    tickets = load_dataset(FIX)
    c0 = load_config(profile="small")
    c1 = load_config(profile="small", overrides={"audit_block": 1})
    assert "audit_block" not in sets._params(c0, 1, "h") and sets._params(c1, 1, "h")["audit_block"] == 1
    ids = order_ids(tickets, c0)
    size = c0.seeds_primary * 2 * c0.audit_size
    b1 = sets._draw(tickets, c1, 2)
    a = c1.audit_size
    assert [t["message_id"] for t in b1["audit_pre"]] == ids[size + 2 * a : size + 3 * a]
    assert [t["message_id"] for t in b1["audit_post"]] == ids[size + 3 * a : size + 4 * a]
    used = {t["message_id"] for k in ("stream", "gate_a_v1", "gate_a_v2", "gate_b_pool") for t in b1[k]}
    assert not used & set(ids[size : 2 * size])  # block 1 is reserved
    b0 = sets._draw(tickets, c0, 2)
    assert [t["message_id"] for t in b0["audit_pre"]] == ids[2 * a : 3 * a]


def test_extra_sets_avoid_the_block_in_use(tmp_path):
    tickets = load_dataset(FIX)
    c1 = load_config(profile="small", overrides={"audit_block": 1})
    base = sets.ensure_sets(tickets, c1, 101, "x", "h", tmp_path)
    extra = sets.ensure_extra_sets(tickets, c1, 101, base, "x", "h", tmp_path)
    size = c1.seeds_primary * 2 * c1.audit_size
    block1 = set(order_ids(tickets, c1)[size : 2 * size])
    assert not {t["message_id"] for rows in extra.values() for t in rows} & block1


def test_the_ledger_refuses_a_second_read_only_within_the_same_block(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(json.dumps({"experiment_id": "headline", "arm": "B", "seed": 1, "set": "audit_pre", "time": "t"}) + "\n")
    policy = PolicySet.from_data(REPO_ROOT / "data", DRIFT)
    for block, refused in ((0, True), (1, False)):
        cfg = load_config(profile="small", overrides={"audit_block": block})
        bundle = sets.SetBundle(1, {"audit_pre": [], "audit_post": []})
        conn = init_episode_db(tmp_path / f"b{block}.db")
        reader = AuditReader(cfg, bundle, policy, ledger, "hybrid", "B", 1)
        day = scheduled_day_index(cfg, "audit_pre")
        if refused:
            with pytest.raises(AuditRefused):
                reader.read(conn, "audit_pre", day, None, lambda end: None, 1)  # type: ignore[arg-type]
        else:
            reader.read(conn, "audit_pre", day, None, lambda end: None, 1)  # type: ignore[arg-type]
            assert json.loads(ledger.read_text().splitlines()[-1])["audit_block"] == 1
