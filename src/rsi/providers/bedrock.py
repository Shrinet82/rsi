"""AWS Bedrock Converse provider (the default). Temperature 0; the model has no tools or file access."""
from __future__ import annotations

import itertools
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, EndpointConnectionError, ReadTimeoutError

from rsi.config import Config
from rsi.interfaces import ModelRequest, ModelResponse, ProviderError, ProviderPaused
from rsi.providers import parse_json_object

TRANSIENT = {"ThrottlingException", "ServiceUnavailableException", "ModelTimeoutException", "InternalServerException", "ModelNotReadyException"}
CREDENTIALS = {"ExpiredTokenException", "UnrecognizedClientException", "InvalidSignatureException", "ExpiredToken"}
CONFIG_ERRORS = {"ResourceNotFoundException", "ValidationException"}


class BedrockProvider:
    """Calls go round-robin over one client per region in `aws_regions` (each region has its own request quota); a
    failed attempt retries in the next region. The region only routes the call: model and identity do not change."""

    def __init__(self, cfg: Config, client: Any = None, sleep: Callable[[float], None] = time.sleep, clients: list[Any] | None = None):
        self.cfg = cfg
        self.sleep = sleep
        if clients is None:
            if client is not None:
                clients = [client]
            else:
                boto = BotoConfig(retries={"max_attempts": 1}, read_timeout=cfg.call_timeout_s, max_pool_connections=cfg.get("workers", 10) + 2)
                clients = [boto3.Session(profile_name=cfg.aws_profile, region_name=r).client("bedrock-runtime", config=boto)
                           for r in cfg.get("aws_regions") or [cfg.aws_region]]
        self.clients = clients
        self.client = clients[0]
        self._next = itertools.count()
        self._lock = threading.Lock()
        self.version = f"boto3 {boto3.__version__}"

    def _client(self) -> Any:
        with self._lock:
            return self.clients[next(self._next) % len(self.clients)]

    def _model_and_tokens(self, request: ModelRequest) -> tuple[str, int]:
        if request.caller == "proposer":
            return self.cfg.proposer_model, self.cfg.max_tokens_proposer
        return self.cfg.model, self.cfg.max_tokens_classifier

    def identity(self, request: ModelRequest) -> dict:
        model, max_tokens = self._model_and_tokens(request)
        return {"model": model, "temperature": self.cfg.temperature, "max_tokens": max_tokens, "provider_version": self.version}

    def _price(self, model: str, tin: int, tout: int) -> float:
        pin, pout = self.cfg.price_per_m_tokens.get(model, (0.0, 0.0))
        return (tin * pin + tout * pout) / 1e6

    def complete(self, request: ModelRequest) -> ModelResponse:
        model, max_tokens = self._model_and_tokens(request)
        retries = self.cfg.provider_retries
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.time()
            try:
                r = self._client().converse(
                    modelId=model,
                    system=[{"text": request.system}],
                    messages=[{"role": "user", "content": [{"text": request.user}]}],
                    inferenceConfig={"maxTokens": max_tokens, "temperature": self.cfg.temperature},
                )
            except ClientError as e:
                code = e.response["Error"]["Code"]
                msg = e.response["Error"].get("Message", "")
                if code in TRANSIENT:
                    last = e
                    if attempt < retries:
                        self.sleep(2**attempt)
                    continue
                if code == "ServiceQuotaExceededException":
                    raise ProviderPaused("usage_cap") from e
                if code in CREDENTIALS or (code == "AccessDeniedException" and any(w in msg.lower() for w in ("credential", "signature", "token"))):
                    raise ProviderPaused("login_expired") from e
                if code in CONFIG_ERRORS or code == "AccessDeniedException":
                    raise ProviderError("config", f"{code}: {msg[:160]}") from e
                raise ProviderError("nonzero_exit", f"{code}: {msg[:160]}") from e
            except (ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError) as e:
                last = e
                if attempt < retries:
                    self.sleep(2**attempt)
                continue
            except BotoCoreError as e:  # missing profile or credentials
                raise ProviderPaused("login_expired") from e
            blocks = [b["text"] for b in r["output"]["message"]["content"] if "text" in b]
            text = blocks[-1] if blocks else ""
            u = r["usage"]
            return ModelResponse(
                text=text, parsed=parse_json_object(text), model=model, provider_version=self.version,
                duration_ms=int((time.time() - t0) * 1000), from_cache=False, call_id="",
                input_tokens=u["inputTokens"], output_tokens=u["outputTokens"],
                cost_usd=self._price(model, u["inputTokens"], u["outputTokens"]))
        if isinstance(last, ClientError) and last.response["Error"]["Code"] == "ThrottlingException":
            raise ProviderPaused("usage_cap", (datetime.now() + timedelta(seconds=60)).isoformat(timespec="seconds"))
        raise ProviderError("timeout", str(last)[:160])
