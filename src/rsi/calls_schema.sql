-- Shared model-call log and cache: runs/<experiment_id>/calls_<seed>.db. Append-only (triggers from db.py).
CREATE TABLE IF NOT EXISTS calls (
  call_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, repeat_index INTEGER NOT NULL DEFAULT 0,
  caller TEXT NOT NULL CHECK (caller IN ('triage','proposer','gate','audit','probe')),
  episode_id TEXT, run_id TEXT, model TEXT NOT NULL, provider_version TEXT NOT NULL,
  started_at TEXT NOT NULL, duration_ms INTEGER, response TEXT NOT NULL,
  input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
  status TEXT NOT NULL CHECK (status IN ('ok','invalid')),
  UNIQUE (request_hash, repeat_index));
