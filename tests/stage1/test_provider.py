import boto3
import pytest
from botocore.stub import Stubber

from rsi.config import load_config
from rsi.interfaces import ModelRequest, ProviderError, ProviderPaused
from rsi.providers.bedrock import BedrockProvider

OK = '{"is_ticket": true, "area": "sync", "priority": "P2"}'


def converse_ok(text=OK, blocks=None):
    content = blocks or [{"text": text}]
    return {"output": {"message": {"role": "assistant", "content": content}}, "stopReason": "end_turn",
            "usage": {"inputTokens": 1000, "outputTokens": 30, "totalTokens": 1030}, "metrics": {"latencyMs": 5}}


def make(cfg=None):
    client = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y")
    stub = Stubber(client)
    sleeps = []
    prov = BedrockProvider(cfg or load_config(), client=client, sleep=sleeps.append)
    return prov, stub, sleeps


def req(caller="triage"):
    return ModelRequest(system="sys", user="usr", json_schema=None, caller=caller, episode_id="e")


def err(stub, code, status=400, msg="m"):
    stub.add_client_error("converse", service_error_code=code, service_message=msg, http_status_code=status)


def test_ok_parses_and_prices_tokens():
    prov, stub, _ = make()
    stub.add_response("converse", converse_ok(), {"modelId": "us.amazon.nova-lite-v1:0", "system": [{"text": "sys"}],
                      "messages": [{"role": "user", "content": [{"text": "usr"}]}], "inferenceConfig": {"maxTokens": 200, "temperature": 0}})
    with stub:
        r = prov.complete(req())
    assert r.parsed["area"] == "sync" and r.input_tokens == 1000
    assert r.cost_usd == pytest.approx((1000 * 0.06 + 30 * 0.24) / 1e6)


def test_non_text_block_before_text_is_ignored():
    prov, stub, _ = make()
    stub.add_response("converse", converse_ok(blocks=[{"guardContent": {"text": {"text": "x"}}}, {"text": OK}]))
    with stub:
        assert prov.complete(req()).parsed["priority"] == "P2"


def test_throttling_twice_then_success_backs_off():
    prov, stub, sleeps = make()
    err(stub, "ThrottlingException", 429)
    err(stub, "ThrottlingException", 429)
    stub.add_response("converse", converse_ok())
    with stub:
        assert prov.complete(req()).parsed is not None
    assert sleeps == [1, 2]


def test_persistent_throttling_pauses_with_resume_after():
    prov, stub, _ = make()
    for _ in range(4):
        err(stub, "ThrottlingException", 429)
    with stub, pytest.raises(ProviderPaused) as e:
        prov.complete(req())
    assert e.value.reason == "usage_cap" and e.value.resume_after


def test_expired_credentials_pause_as_login_expired():
    prov, stub, _ = make()
    err(stub, "ExpiredTokenException", 400)
    with stub, pytest.raises(ProviderPaused) as e:
        prov.complete(req())
    assert e.value.reason == "login_expired"


@pytest.mark.parametrize("code,msg", [("ResourceNotFoundException", "gone"), ("AccessDeniedException", "model is not available for this account"),
                                      ("ValidationException", "bad")])
def test_config_errors_are_not_retried(code, msg):
    prov, stub, sleeps = make()
    err(stub, code, 400, msg)
    with stub, pytest.raises(ProviderError) as e:
        prov.complete(req())
    assert e.value.kind == "config" and sleeps == []


def test_access_denied_about_credentials_is_login_expired():
    prov, stub, _ = make()
    err(stub, "AccessDeniedException", 403, "The security token is invalid, check your credentials")
    with stub, pytest.raises(ProviderPaused) as e:
        prov.complete(req())
    assert e.value.reason == "login_expired"


def test_quota_exceeded_pauses_as_usage_cap():
    prov, stub, _ = make()
    err(stub, "ServiceQuotaExceededException", 400)
    with stub, pytest.raises(ProviderPaused) as e:
        prov.complete(req())
    assert e.value.reason == "usage_cap"


def test_server_errors_retry_then_timeout():
    prov, stub, sleeps = make()
    for _ in range(4):
        err(stub, "ServiceUnavailableException", 503)
    with stub, pytest.raises(ProviderError) as e:
        prov.complete(req())
    assert e.value.kind == "timeout" and sleeps == [1, 2, 4]


def test_invalid_json_is_returned_for_the_consumer_to_judge():
    prov, stub, _ = make()
    stub.add_response("converse", converse_ok("not json at all"))
    with stub:
        r = prov.complete(req())
    assert r.parsed is None and r.text == "not json at all"


def test_proposer_uses_proposer_model_and_token_limit():
    prov, _, _ = make()
    assert prov.identity(req("proposer")) == {"model": "mistral.mistral-large-3-675b-instruct", "temperature": 0,
                                              "max_tokens": 800, "provider_version": prov.version}
    assert prov.identity(req("triage"))["model"] == "us.amazon.nova-lite-v1:0"
    assert prov.identity(req("gate"))["max_tokens"] == 200
