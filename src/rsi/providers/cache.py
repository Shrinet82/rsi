"""Read-through cache over a raw provider, backed by the shared per-seed `calls` table."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections import defaultdict
from datetime import datetime
from typing import Protocol

from rsi.interfaces import ModelRequest, ModelResponse
from rsi.providers import parse_json_object
from rsi.providers.budget import CallBudget


class RawProvider(Protocol):
    def identity(self, request: ModelRequest) -> dict: ...

    def complete(self, request: ModelRequest) -> ModelResponse: ...


def request_hash(identity: dict, request: ModelRequest) -> str:
    body = {
        "model": identity["model"], "temperature": identity["temperature"], "max_tokens": identity["max_tokens"],
        "provider_version": identity["provider_version"], "system": request.system, "user": request.user,
        "schema": request.json_schema, "repeat_index": request.repeat_index,
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


class CachedProvider:
    def __init__(self, inner: RawProvider, calls_conn: sqlite3.Connection, budget: CallBudget):
        self.inner, self.conn, self.budget = inner, calls_conn, budget
        self._lock = threading.Lock()
        self.requests: dict[str, int] = defaultdict(int)
        self.calls: dict[str, int] = defaultdict(int)

    def identity(self, request: ModelRequest) -> dict:
        return self.inner.identity(request)

    def complete(self, request: ModelRequest) -> ModelResponse:
        ident = self.inner.identity(request)
        h = request_hash(ident, request)
        with self._lock:
            self.requests[request.episode_id] += 1
            row = self.conn.execute("SELECT * FROM calls WHERE request_hash=? AND repeat_index=?", (h, request.repeat_index)).fetchone()
        if row is not None:
            return ModelResponse(
                text=row["response"], parsed=parse_json_object(row["response"]), model=row["model"],
                provider_version=row["provider_version"], duration_ms=row["duration_ms"] or 0, from_cache=True,
                call_id=row["call_id"], input_tokens=row["input_tokens"] or 0, output_tokens=row["output_tokens"] or 0,
                cost_usd=0.0, status=row["status"])
        self.budget.charge(request.caller, request.episode_id, request.run_id)
        resp = self.inner.complete(request)
        status = "ok" if parse_json_object(resp.text) is not None else "invalid"
        call_id = f"{h[:16]}_{request.repeat_index}"
        with self._lock:
            try:
                self.conn.execute(
                    "INSERT INTO calls (call_id, request_hash, repeat_index, caller, episode_id, run_id, model, provider_version, "
                    "started_at, duration_ms, response, input_tokens, output_tokens, cost_usd, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (call_id, h, request.repeat_index, request.caller, request.episode_id, request.run_id, resp.model,
                     resp.provider_version, datetime.now().isoformat(timespec="seconds"), resp.duration_ms, resp.text,
                     resp.input_tokens, resp.output_tokens, resp.cost_usd, status))
            except sqlite3.IntegrityError:
                pass  # another worker stored the same request first
            self.calls[request.episode_id] += 1
        self.budget.add_cost(resp.cost_usd)
        resp.call_id, resp.status, resp.from_cache = call_id, status, False
        return resp

    def flush_counters(self, episode_conn: sqlite3.Connection, episode_id: str) -> None:
        """Copy the in-memory counters into the (mutable) episodes row."""
        episode_conn.execute(
            "UPDATE episodes SET requests_issued=?, calls_made=? WHERE episode_id=?",
            (self.requests[episode_id], self.calls[episode_id], episode_id))
