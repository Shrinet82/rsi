from contextlib import ExitStack

import boto3
from botocore.stub import Stubber

from rsi.config import load_config
from rsi.interfaces import ModelRequest
from rsi.providers.bedrock import BedrockProvider

OK = '{"is_ticket": true, "area": "sync", "priority": "P2"}'
RESP = {"output": {"message": {"role": "assistant", "content": [{"text": OK}]}}, "stopReason": "end_turn",
        "usage": {"inputTokens": 10, "outputTokens": 3, "totalTokens": 13}, "metrics": {"latencyMs": 5}}
REGIONS = ("us-east-1", "us-east-2", "us-west-2")


def make():
    clients = [boto3.client("bedrock-runtime", region_name=r, aws_access_key_id="x", aws_secret_access_key="y") for r in REGIONS]
    stubs = [Stubber(c) for c in clients]
    return BedrockProvider(load_config(), sleep=lambda s: None, clients=clients), stubs


def req():
    return ModelRequest(system="sys", user="usr", json_schema=None, caller="triage", episode_id="e")


def test_config_lists_the_two_usable_regions_and_seven_workers():
    cfg = load_config()
    assert cfg.aws_regions == ["us-east-1", "us-west-2"] and cfg.workers == 7 and cfg.aws_region == cfg.aws_regions[0]


def test_calls_go_round_robin_over_the_regions():
    prov, stubs = make()
    for s in stubs:
        s.add_response("converse", RESP)
        s.add_response("converse", RESP)
    with ExitStack() as st:
        for s in stubs:
            st.enter_context(s)
        for _ in range(6):
            assert prov.complete(req()).parsed["area"] == "sync"
        for s in stubs:
            s.assert_no_pending_responses()  # each region served exactly two calls


def test_a_throttled_attempt_retries_in_the_next_region():
    prov, stubs = make()
    stubs[0].add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
    stubs[1].add_response("converse", RESP)
    with stubs[0], stubs[1], stubs[2]:
        assert prov.complete(req()).parsed is not None
        stubs[0].assert_no_pending_responses()
        stubs[1].assert_no_pending_responses()


def test_identity_does_not_depend_on_the_region_so_cache_keys_stay_valid():
    prov, _ = make()
    single = BedrockProvider(load_config(), client=boto3.client("bedrock-runtime", region_name="us-east-2",
                                                                aws_access_key_id="x", aws_secret_access_key="y"))
    assert prov.identity(req()) == single.identity(req())
