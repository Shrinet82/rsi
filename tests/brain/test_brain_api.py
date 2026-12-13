import pytest
from fastapi.testclient import TestClient

from rsi.brain import CONTRACT
from rsi.brain.api import FirstAreaProvider, create_app
from rsi.brain.settings import SettingsError, load
from rsi.interfaces import ProviderError, ProviderPaused
from rsi.providers.fake import FakeProvider

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
AREAS = [{"id": 1, "name": "billing", "description": "payments"}, {"id": 2, "name": "frontend", "description": "pages"}]


def rows(n, llm_priority="P2"):
    out = []
    for i in range(n):
        billing = i % 2 == 0
        out.append({"ticket_id": i, "text": f"refund {i} card charged twice invoice" if billing else f"button {i} css misaligned page",
                    "area_id": 1 if billing else 2, "priority": "P1" if billing else "P3", "llm_area_id": 1 if billing else 2,
                    "llm_priority": llm_priority, "first_at": "2027-01-01T00:00:00", "judged_in": None})
    return out


def corpus(n=60, version=1, **kw):
    return {"db_id": "db1", "corpus_version": version, "areas": AREAS, "rows": rows(n, **kw)}


def suggest_body(text="refund request: card charged twice", tau=(1.01, 1.01), version=1):
    return {"db_id": "db1", "corpus_version": version, "ticket_id": 99, "text": text, "prompt_editable": "",
            "tau_area": tau[0], "tau_priority": tau[1], "deadline_ms": 50000}


def oracle(text):
    area = "billing" if "refund" in text or "card" in text else "frontend"
    return {"correct": (True, area, "P2"), "wrong": (True, area, "P2")}


@pytest.fixture
def client():
    cfg = load({"RSI_BRAIN_TOKEN": TOKEN, "RSI_BRAIN_PROVIDER": "fake"})
    with TestClient(create_app(cfg, FakeProvider(oracle, 1.0))) as c:
        yield c


def test_settings_require_a_long_token_and_a_region_for_bedrock():
    for env, msg in (({}, "RSI_BRAIN_TOKEN"), ({"RSI_BRAIN_TOKEN": TOKEN}, "AWS_REGION")):
        with pytest.raises(SettingsError, match=msg):
            load(env)
    cfg = load({"RSI_BRAIN_TOKEN": TOKEN, "AWS_REGION": "eu-west-1", "RSI_MODEL": "m2"})
    assert cfg.aws_regions == ["eu-west-1"] and cfg.model == "m2" and cfg.call_timeout_s == 20 and cfg.provider_retries == 1


def test_auth_is_required_except_for_health(client):
    assert client.post("/v1/corpus", json=corpus()).status_code == 401
    assert client.post("/v1/corpus", json=corpus(), headers={"Authorization": "Bearer wrong"}).status_code == 401
    h = client.get("/v1/health").json()
    assert h["contract"] == CONTRACT and h["corpus_version"] is None


def test_suggest_needs_the_pushed_corpus_then_answers_the_contract_shape(client):
    r = client.post("/v1/suggest", json=suggest_body(), headers=AUTH)
    assert r.status_code == 409 and r.json()["error"] == "corpus_needed"
    assert client.post("/v1/corpus", json=corpus(), headers=AUTH).json() == {"contract": CONTRACT, "corpus_version": 1, "rows": 60}
    body = client.post("/v1/suggest", json=suggest_body(), headers=AUTH).json()
    assert body["contract"] == CONTRACT and body["needs_human"] is False
    assert body["llm"] == {"area_id": 1, "priority": "P2"}
    assert body["final"] == {"area_id": 1, "priority": "P2", "learner_area": False, "learner_priority": False}  # tau = never
    assert body["learner"]["priority"] == "P1" and 0 < body["learner"]["p_priority"] <= 1 and len(body["usage"]) == 1
    trusted = client.post("/v1/suggest", json=suggest_body(tau=(1.01, 0.5)), headers=AUTH).json()
    assert trusted["final"]["priority"] == "P1" and trusted["final"]["learner_priority"] is True
    assert client.post("/v1/suggest", json=suggest_body(version=2), headers=AUTH).status_code == 409


def test_contract_mismatch_and_bad_input(client):
    client.post("/v1/corpus", json=corpus(), headers=AUTH)
    r = client.post("/v1/suggest", json={**suggest_body(), "contract": CONTRACT + 1}, headers=AUTH)
    assert r.status_code == 426 and r.json()["error"] == "contract_mismatch"
    bad = {**corpus(), "rows": [{**rows(1)[0], "area_id": 77}]}
    assert client.post("/v1/corpus", json=bad, headers=AUTH).json()["error"] == "bad_corpus"
    r = client.post("/v1/suggest", json={**suggest_body(), "prompt_editable": "{{TICKET}} inside"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"] == "bad_prompt"


class Failing:
    def __init__(self, exc):
        self.exc = exc

    def complete(self, request):
        raise self.exc


@pytest.mark.parametrize("exc,status,code", [
    (ProviderPaused("usage_cap"), 429, "throttled"),
    (ProviderPaused("login_expired"), 503, "credentials"),
    (ProviderError("config", "model not enabled"), 422, "config"),
    (ProviderError("timeout", "slow"), 429, "throttled"),
])
def test_provider_failures_map_to_the_error_table(exc, status, code):
    cfg = load({"RSI_BRAIN_TOKEN": TOKEN, "RSI_BRAIN_PROVIDER": "fake"})
    with TestClient(create_app(cfg, Failing(exc))) as c:
        c.post("/v1/corpus", json=corpus(), headers=AUTH)
        r = c.post("/v1/suggest", json=suggest_body(), headers=AUTH)
        assert (r.status_code, r.json()["error"]) == (status, code)
        if status == 429:
            assert r.json()["retry_after_s"] >= 1


def test_improve_runs_the_gate_in_a_worker_process(client):
    client.post("/v1/corpus", json=corpus(60), headers=AUTH)
    req = {"db_id": "db1", "corpus_version": 1, "current": {"tau_area": 1.01, "tau_priority": 1.01}, "seed": 3,
           "now": "2027-06-01T00:00:00"}
    assert client.post("/v1/improve", json=req, headers=AUTH).json()["status"] == "not_ready"
    client.post("/v1/corpus", json=corpus(200, version=2), headers=AUTH)
    r = client.post("/v1/improve", json={**req, "corpus_version": 2}, headers=AUTH).json()
    assert r["status"] == "promoted" and r["candidate"]["tau_priority"] <= 1.0 and len(r["judge_ids"]) == 120


def test_dry_run_provider_answers_the_first_area():
    cfg = load({"RSI_BRAIN_TOKEN": TOKEN, "RSI_BRAIN_PROVIDER": "fake"})
    with TestClient(create_app(cfg, FirstAreaProvider())) as c:
        c.post("/v1/corpus", json=corpus(), headers=AUTH)
        body = c.post("/v1/suggest", json=suggest_body("anything at all"), headers=AUTH).json()
        assert body["final"]["area_id"] == 1 and body["final"]["priority"] == "P3"
