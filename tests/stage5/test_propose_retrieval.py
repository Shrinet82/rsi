import json

import pytest

from rsi.interfaces import KillRefused, ModelResponse
from rsi.optimizer.propose_retrieval import propose_settings


class Stub:
    def __init__(self, replies):
        self.replies, self.requests = list(replies), []

    def complete(self, req):
        self.requests.append(req)
        parsed = self.replies.pop(0)
        return ModelResponse(text=json.dumps(parsed), parsed=parsed, model="m", provider_version="v", duration_ms=1, from_cache=False,
                             call_id="", input_tokens=1, output_tokens=1, cost_usd=0.0)


def call(stub, tmp_path):
    return propose_settings(stub, "ep", "r1", "SYSTEM", {"k": 8}, [({"k": 4}, 0.31)], [("sync/P2 -> tabs/P2", 5)], kill_root=tmp_path)


def test_returns_at_most_three_dicts_from_one_proposer_call_without_ticket_text(tmp_path):
    stub = Stub([{"candidates": [{"k": 1}, {"k": 2}, "bad", {"k": 3}, {"k": 4}]}])
    assert call(stub, tmp_path) == [{"k": 1}, {"k": 2}, {"k": 3}]
    (req,) = stub.requests
    assert req.caller == "proposer" and req.run_id == "r1" and req.repeat_index == 0
    assert "CURRENT" in req.user and "TRIED" in req.user and '{"k": 4} -> 0.310' in req.user and "sync/P2 -> tabs/P2: 5" in req.user


def test_two_unusable_replies_give_an_empty_list_and_the_retry_differs(tmp_path):
    stub = Stub([{"text": "no"}, {"candidates": []}])
    assert call(stub, tmp_path) == []
    assert len(stub.requests) == 2 and stub.requests[0].user != stub.requests[1].user and stub.requests[1].repeat_index == 1


def test_kill_file_refuses_before_any_call(tmp_path):
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "KILL").write_text("")
    stub = Stub([])
    with pytest.raises(KillRefused):
        call(stub, tmp_path)
    assert stub.requests == []
