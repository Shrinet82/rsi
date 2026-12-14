"""The brain's HTTP contract (product_design.md section 8). Run with one worker:

    uvicorn rsi.brain.api:app --host 0.0.0.0 --port 8000 --workers 1
"""
from __future__ import annotations

import asyncio
import functools
import hmac
import json
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from rsi.brain import CONTRACT, gate
from rsi.brain.service import Brain, BrainError, now
from rsi.brain.settings import load
from rsi.config import Config
from rsi.interfaces import ModelProvider, ModelRequest, ModelResponse


def make_provider(cfg: Config) -> ModelProvider:
    if cfg.provider == "fake":
        return FirstAreaProvider()
    from rsi.providers.bedrock import BedrockProvider
    return BedrockProvider(cfg)


class FirstAreaProvider:
    """A dry run without model calls: every ticket gets the first listed area and P3 (also used by the contract test)."""

    def complete(self, request: ModelRequest) -> ModelResponse:
        first = request.system.split("Areas:\n", 1)[1].split("\n", 1)[0]
        area = first.removeprefix("- ").split(":", 1)[0]
        out = json.dumps({"area": area, "priority": "P3"})
        return ModelResponse(text=out, parsed=json.loads(out), model="fake", provider_version="fake-1", duration_ms=1,
                             from_cache=False, call_id="", input_tokens=10, output_tokens=5, cost_usd=0.0)


def create_app(cfg: Config | None = None, provider: ModelProvider | None = None) -> FastAPI:
    cfg = cfg or load(os.environ)
    brain = Brain(cfg, provider or make_provider(cfg))
    pool: dict[str, ProcessPoolExecutor] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        pool["improve"] = ProcessPoolExecutor(max_workers=1)  # the CPU-heavy gate never blocks suggestions
        yield
        pool["improve"].shutdown(cancel_futures=True)

    app = FastAPI(title="rsi-brain", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"auto_configure": False})  # no exporters from OTEL_* environment variables

    def error(status: int, code: str, **extra: Any) -> JSONResponse:
        return JSONResponse({"contract": CONTRACT, "error": code, **extra}, status_code=status)

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path == "/v1/health":
            return await call_next(request)
        given = request.headers.get("authorization", "")
        if not hmac.compare_digest(given.encode(), f"Bearer {cfg.brain_token}".encode()):
            return error(401, "unauthorized")
        return await call_next(request)

    async def body_of(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise BrainError(422, "bad_request", detail="body is not JSON") from None
        if not isinstance(body, dict):
            raise BrainError(422, "bad_request", detail="body must be a JSON object")
        if body.get("contract", CONTRACT) != CONTRACT:
            raise BrainError(426, "contract_mismatch", want=CONTRACT)
        return body

    @app.exception_handler(BrainError)
    async def brain_error(_: Request, e: BrainError) -> JSONResponse:
        return error(e.status, e.code, **e.extra)

    @app.get("/v1/health")
    async def health() -> dict:
        return {"contract": CONTRACT, "model": cfg.model, "provider": cfg.provider, "corpus_version": brain.corpus_version}

    @app.post("/v1/corpus")
    async def corpus(request: Request) -> dict:
        c = brain.load_corpus(await body_of(request))
        return {"contract": CONTRACT, "corpus_version": c.version, "rows": len(c.rows)}

    @app.post("/v1/suggest")
    async def suggest(request: Request) -> dict:
        body = await body_of(request)
        return {"contract": CONTRACT, **await asyncio.to_thread(brain.suggest, body)}

    @app.post("/v1/improve")
    async def improve(request: Request) -> dict:
        body = await body_of(request)
        c = brain.corpus_for(body)
        try:
            current, seed = dict(body["current"]), int(body.get("seed", 0))
        except (KeyError, TypeError, ValueError):
            raise BrainError(422, "bad_request", detail="current {tau_area, tau_priority} is required") from None
        min_fresh = body.get("min_fresh") or 100
        if not isinstance(min_fresh, int) or min_fresh < 20:
            raise BrainError(422, "bad_request", detail="min_fresh must be a whole number of at least 20")
        run = partial(gate.run, c.rows, c.area_names, current, seed, body.get("now") or now(), min_fresh=min_fresh,
                      min_gain_points=cfg.gate_min_gain_points, alpha=cfg.gate_alpha, min_labels=cfg.learner_min_labels)
        result = await asyncio.get_running_loop().run_in_executor(pool["improve"], run)
        return {"contract": CONTRACT, **result}

    return app


@functools.cache
def _env_app() -> FastAPI:
    return create_app()


def __getattr__(name: str) -> Any:  # `uvicorn rsi.brain.api:app` builds the app from the environment on first use
    if name == "app":
        return _env_app()
    raise AttributeError(name)
