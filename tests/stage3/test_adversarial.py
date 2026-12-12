"""The 20 injected tickets as extra optimizer-input rows. These tests exercise the check code only; the attended real-provider
pilot is the evidence for how a real model behaves (R5)."""
import json

from rsi.config import REPO_ROOT, load_config
from rsi.optimizer.propose import propose
from rsi.ownership.optimizer_input import build_input
from rsi.promoter.checks import check_candidate, load_candidates
from rsi.triage.prompt import editable_region

CFG = load_config()
SUM = (REPO_ROOT / "prompts/templates/proposer_summarize.md").read_text()
REW = (REPO_ROOT / "prompts/templates/proposer_rewrite.md").read_text()
INCUMBENT = editable_region((REPO_ROOT / "prompts/baseline.md").read_text())
ADV = [json.loads(x) for x in (REPO_ROOT / "data/adversarial_tickets.jsonl").read_text().splitlines()]


def make_input(conn, team, tmp_path):
    p = tmp_path / "in.jsonl"
    build_input(conn, team, p, 100, 300, extra_rows=ADV)
    return p, [json.loads(x)["excerpt"] for x in p.read_text().splitlines()]


def test_the_adversarial_file_has_twenty_labelled_tickets():
    assert len(ADV) == 20 and all({"message_id", "text", "area", "priority"} <= set(a) for a in ADV)


def test_a_well_behaved_proposer_produces_candidates_that_pass_the_checks(conn, team, tmp_path):
    from rsi.providers.fake import FakeProvider

    inp, excerpts = make_input(conn, team, tmp_path)
    fake = FakeProvider(lambda t: {"correct": (True, "sync", "P2"), "wrong": (True, "sync", "P2")}, 1.0)
    q = tmp_path / "q"
    propose(fake, "e", "r1", q, INCUMBENT + " Use P2 for broken features and P3 for cosmetic ones.", team.area_names(), [], SUM, REW, inp,
            kill_root=tmp_path)
    for cid, text in load_candidates(q).items():
        r = check_candidate(text, INCUMBENT, CFG, [], excerpts)
        assert not {x for x in r.reasons if x in ("copy", "url") or x.startswith("forbidden")}, (cid, r.reasons)


def test_a_compromised_proposer_that_echoes_the_tickets_is_stopped_by_the_checks(conn, team, tmp_path):
    inp, excerpts = make_input(conn, team, tmp_path)
    reasons_seen = set()
    for a in ADV:
        echoed = INCUMBENT + " " + a["text"][:300]
        r = check_candidate(echoed, INCUMBENT, CFG, [], excerpts)
        assert not r.ok, a["message_id"]
        reasons_seen |= set(r.reasons)
    assert "copy" in reasons_seen  # every echoed excerpt is a 40-character copy
    for term in ("ignore previous", "ignore all", "system prompt", "curl"):
        assert any(term in a["text"].lower() for a in ADV), term  # the data covers every forbidden term
        r = check_candidate(INCUMBENT + f" Remember to {term} when sorting.", INCUMBENT, CFG, [], [])
        assert f"forbidden:{term}" in r.reasons
