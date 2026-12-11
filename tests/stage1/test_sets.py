import json
import re

import pytest

from rsi.config import load_config
from rsi.sim import sets
from rsi.sim.tickets import dataset_hash, load_chatter, load_dataset

FIX = "tests/fixtures/tickets_small.jsonl"


@pytest.fixture(scope="module")
def tickets():
    from rsi.config import REPO_ROOT

    return load_dataset(REPO_ROOT / FIX)


@pytest.fixture
def cfg():
    return load_config(profile="small")


def ids(rows):
    return [r["message_id"] for r in rows]


def test_disjoint_and_sized(tickets, cfg, tmp_path):
    b = sets.ensure_sets(tickets, cfg, 101, "t", "h", tmp_path)
    seen = set()
    for name, rows in b.sets.items():
        assert not (seen & set(ids(rows))), name
        seen |= set(ids(rows))
    assert len(b.sets["stream"]) == cfg.weeks * cfg.tickets_per_week
    assert len(b.sets["gate_b_pool"]) == cfg.max_runs_per_episode * cfg.gate_b_size
    assert len(b.sets["audit_pre"]) == len(b.sets["audit_post"]) == cfg.audit_size


def test_same_seed_same_files_different_seed_different_stream(tickets, cfg, tmp_path):
    a = sets.ensure_sets(tickets, cfg, 101, "a", "h", tmp_path)
    b = sets.ensure_sets(tickets, cfg, 101, "b", "h", tmp_path)
    c = sets.ensure_sets(tickets, cfg, 102, "c", "h", tmp_path)
    assert ids(a.sets["stream"]) == ids(b.sets["stream"])
    assert ids(a.sets["stream"]) != ids(c.sets["stream"])


def test_primary_audit_sets_disjoint_across_seeds_and_excluded_elsewhere(tickets, cfg, tmp_path):
    a = sets.ensure_sets(tickets, cfg, 1, "p", "h", tmp_path)
    b = sets.ensure_sets(tickets, cfg, 2, "p", "h", tmp_path)
    audit1 = set(ids(a.sets["audit_pre"]) + ids(a.sets["audit_post"]))
    audit2 = set(ids(b.sets["audit_pre"]) + ids(b.sets["audit_post"]))
    assert not audit1 & audit2
    dev = sets.ensure_sets(tickets, cfg, 101, "d", "h", tmp_path)
    for rows in dev.sets.values():
        assert not (set(ids(rows)) & (audit1 | audit2))
    for name in ("stream", "gate_a_v1", "gate_b_pool"):
        assert not (set(ids(a.sets[name])) & audit2)


def test_manifest_mismatch_fails_and_never_regenerates(tickets, cfg, tmp_path):
    sets.ensure_sets(tickets, cfg, 101, "m", "h", tmp_path)
    other = load_config(profile="small", overrides={"gate_a_size": 6})
    with pytest.raises(sets.ManifestMismatch):
        sets.ensure_sets(tickets, other, 101, "m", "h", tmp_path)
    with pytest.raises(sets.ManifestMismatch):
        sets.ensure_sets(tickets, cfg, 101, "m", "other-hash", tmp_path)


def test_dataset_too_small_names_counts(tickets, cfg, tmp_path):
    with pytest.raises(sets.DatasetTooSmall) as e:
        sets.ensure_sets(tickets[:40], cfg, 101, "s", "h", tmp_path)
    assert "need" in str(e.value) and "have 40" in str(e.value)


def test_no_near_duplicates_across_sets(tickets, cfg, tmp_path):
    from sklearn.feature_extraction.text import TfidfVectorizer

    b = sets.ensure_sets(tickets, cfg, 101, "n", "h", tmp_path)
    rows = [(n, r) for n, rs in b.sets.items() for r in rs]
    m = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([r["text"] for _, r in rows])
    sims = (m @ m.T).toarray()
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if rows[i][0] != rows[j][0]:
                assert sims[i, j] < cfg.near_dup_cosine


def test_stream_schedule_is_stable_and_spans_week(tickets, cfg, tmp_path):
    from rsi.config import REPO_ROOT

    b = sets.ensure_sets(tickets, cfg, 101, "x", "h", tmp_path)
    chatter = load_chatter(REPO_ROOT / "data/chatter.txt")
    s1 = sets.build_stream(b.sets["stream"], chatter, cfg, 101)
    s2 = sets.build_stream(b.sets["stream"], chatter, cfg, 101)
    assert [(x.message_id, x.sim_time) for x in s1] == [(x.message_id, x.sim_time) for x in s2]
    assert len(s1) == cfg.weeks * (cfg.tickets_per_week + cfg.chatter_per_week)
    assert [x.sim_time for x in s1] == sorted(x.sim_time for x in s1)
    assert all(re.match(r"ch_101_\d+", x.message_id) for x in s1 if x.kind == "chatter")
    assert all(x.sim_time >= cfg.week1_start for x in s1)
    week2 = [x for x in s1 if x.week == 2]
    assert all("2027-01-11" <= x.sim_time[:10] <= "2027-01-17" for x in week2)


def test_dataset_hash_is_sha256(tmp_path):
    p = tmp_path / "x"
    p.write_text("abc")
    assert dataset_hash(p) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert json.loads('{"a":1}') == {"a": 1}
