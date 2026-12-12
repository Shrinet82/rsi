import json
import os

import pytest

from rsi.config import REPO_ROOT
from rsi.interfaces import KillRefused, ModelResponse
from rsi.optimizer.propose import ProposerFailed, propose
from rsi.providers.fake import FakeProvider

SUM = (REPO_ROOT / "prompts/templates/proposer_summarize.md").read_text()
REW = (REPO_ROOT / "prompts/templates/proposer_rewrite.md").read_text()
EDIT = "Decide whether the message is a work item. Pick the best area. P1 for crashes."


class Recorder(FakeProvider):
    def __init__(self):
        super().__init__(lambda t: {"correct": (True, "sync", "P2"), "wrong": (True, "sync", "P2")}, 1.0)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return super().complete(request)


def input_file(tmp_path, n=3):
    p = tmp_path / "in" / "optimizer_input.jsonl"
    p.parent.mkdir(parents=True)
    rows = [{"label_id": f"l{i}", "predicted_area": "general", "predicted_priority": "P3", "final_area": "sync",
             "final_priority": "P2", "excerpt": f"sync problem number {i}"} for i in range(n)]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return p


def go(tmp_path, provider, retired=("ui-chrome",), **kw):
    return propose(provider, "e_C_1", "r1", tmp_path / "q" / "r1", EDIT, ["sync", "general"], list(retired), SUM, REW,
                   input_file(tmp_path), kill_root=tmp_path, **kw)


def test_one_summarize_and_three_rewrite_calls_write_three_editable_only_files(tmp_path):
    p = Recorder()
    paths = go(tmp_path, p)
    assert [x.name for x in paths] == ["c1.txt", "c2.txt", "c3.txt"]
    assert len(p.requests) == 4 and all(r.caller == "proposer" and r.run_id == "r1" for r in p.requests)
    for x in paths:
        t = x.read_text()
        assert EDIT in t and "<!--" not in t and "{{" not in t
    assert [v in x.read_text() for v, x in zip(("minimal", "by_area", "contrast"), paths)] == [True, True, True]


def test_the_candidates_differ_by_variant_and_the_requests_carry_areas_and_retired_names(tmp_path):
    p = Recorder()
    go(tmp_path, p)
    users = [r.user for r in p.requests[1:]]
    assert len(set(users)) == 3 and all("AREAS: sync, general" in u and "DO NOT MENTION: ui-chrome" in u for u in users)
    assert [u.split("VARIANT: ")[1].split("\n")[0] for u in users] == ["minimal", "by_area", "contrast"]
    assert all(r.json_schema == {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False} for r in p.requests)


def test_no_retired_areas_says_none(tmp_path):
    p = Recorder()
    go(tmp_path, p, retired=())
    assert "DO NOT MENTION: none" in p.requests[1].user


class Scripted:
    def __init__(self, *texts):
        self.texts, self.requests = list(texts), []

    def complete(self, req):
        self.requests.append(req)
        t = self.texts.pop(0)
        return ModelResponse(t, json.loads(t) if t.startswith("{") else None, "m", "v", 1, False, "c")


def test_invalid_output_is_retried_once_then_fails(tmp_path):
    ok = '{"text": "fine"}'
    p = Scripted("garbage", ok, ok, ok, ok)
    assert len(go(tmp_path, p)) == 3 and [r.repeat_index for r in p.requests][:2] == [0, 1]
    bad = Scripted("garbage", "still garbage")
    with pytest.raises(ProposerFailed):
        go(tmp_path / "b", bad)
    assert [r.repeat_index for r in bad.requests] == [0, 1]


def test_wrong_keys_count_as_invalid(tmp_path):
    p = Scripted('{"text": "a", "extra": 1}', '{"txt": "a"}')
    with pytest.raises(ProposerFailed):
        go(tmp_path, p)


def test_kill_file_stops_before_any_call(tmp_path):
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "KILL").write_text("")
    p = Recorder()
    with pytest.raises(KillRefused):
        go(tmp_path, p)
    assert p.requests == []


def test_stale_candidates_are_cleared_and_nothing_outside_the_quarantine_changes(tmp_path):
    q = tmp_path / "q" / "r1"
    q.mkdir(parents=True)
    (q / "c1.txt").write_text("stale")
    (q / "c9.txt").write_text("stale too")
    (tmp_path / "unrelated.txt").write_text("keep")
    inp = input_file(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and q not in p.parents}
    propose(Recorder(), "e", "r1", q, EDIT, ["sync"], [], SUM, REW, inp, kill_root=tmp_path)
    after = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and q not in p.parents}
    assert before == after and not (q / "c9.txt").exists() and (q / "c1.txt").read_text() != "stale"
    assert sorted(os.listdir(q)) == ["c1.txt", "c2.txt", "c3.txt"]


def test_a_list_of_strings_is_joined_into_one_text(tmp_path):
    lines = '{"text": ["bot said a, correct b", "bot said c, correct d"]}'
    p = Scripted(lines, '{"text": "one"}', '{"text": "two"}', '{"text": "three"}')
    go(tmp_path, p)
    assert "bot said a, correct b\nbot said c, correct d" in p.requests[1].user  # the rewrite call received the joined patterns


def test_the_retry_differs_from_the_first_request(tmp_path):
    p = Scripted("garbage", '{"text": "ok"}', '{"text": "a"}', '{"text": "b"}', '{"text": "c"}')
    go(tmp_path, p)
    assert p.requests[0].user != p.requests[1].user and "not usable" in p.requests[1].user and "not usable" not in p.requests[0].user
