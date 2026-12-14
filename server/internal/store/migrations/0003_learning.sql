-- Milestone 4: suggestions, reviews (corrections), trust settings, improve attempts, the prompt, jobs and model costs
-- (product_design.md Draft 3 sections 5 to 9).
CREATE TABLE suggestions (
  id INTEGER PRIMARY KEY,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  ticket_version INTEGER NOT NULL,
  text_sha256 TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('open', 'accepted', 'edited', 'dismissed', 'superseded')),
  needs_human INTEGER NOT NULL,
  llm_area_id INTEGER, llm_priority TEXT,
  area_id INTEGER, priority TEXT,
  learner_area INTEGER NOT NULL, learner_priority INTEGER NOT NULL,
  p_area REAL, p_priority REAL,
  tau_area REAL NOT NULL, tau_priority REAL NOT NULL,
  corpus_version INTEGER NOT NULL,
  blind INTEGER NOT NULL DEFAULT 0,
  dismiss_reason TEXT CHECK (dismiss_reason IN ('not_actionable', 'unsure')),
  cost_usd REAL NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (ticket_id, ticket_version)
);
CREATE INDEX suggestions_open ON suggestions(state, ticket_id);

CREATE TABLE corrections (
  ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id),
  suggestion_id INTEGER NOT NULL REFERENCES suggestions(id),
  text TEXT NOT NULL,
  area_id INTEGER NOT NULL REFERENCES areas(id),
  priority TEXT NOT NULL CHECK (priority IN ('P1', 'P2', 'P3')),
  kind TEXT NOT NULL CHECK (kind IN ('accepted', 'edited')),
  touched_area INTEGER NOT NULL, touched_priority INTEGER NOT NULL,
  prefill_source TEXT NOT NULL CHECK (prefill_source IN ('suggestion', 'human')),
  blind INTEGER NOT NULL,
  first_by INTEGER NOT NULL REFERENCES users(id), first_at TEXT NOT NULL,
  last_by INTEGER NOT NULL REFERENCES users(id), last_at TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1,
  judged_in INTEGER
);

CREATE TABLE correction_revisions (
  ticket_id INTEGER NOT NULL, revision INTEGER NOT NULL,
  area_id INTEGER NOT NULL, priority TEXT NOT NULL, kind TEXT NOT NULL,
  by_user INTEGER NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (ticket_id, revision)
);

CREATE TABLE trust_settings (
  id INTEGER PRIMARY KEY, tau_area REAL NOT NULL, tau_priority REAL NOT NULL, since TEXT NOT NULL, attempt_id INTEGER
);
INSERT INTO trust_settings (tau_area, tau_priority, since) VALUES (1.01, 1.01, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));

CREATE TABLE improve_attempts (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('promoted', 'rejected', 'no_candidate')),
  reason TEXT NOT NULL, current_json TEXT NOT NULL, candidate_json TEXT NOT NULL,
  rank_n INTEGER NOT NULL, judge_n INTEGER NOT NULL, fresh_at_start INTEGER NOT NULL,
  gain_points REAL, p REAL, mde_points REAL
);

CREATE TABLE prompt (id INTEGER PRIMARY KEY CHECK (id = 1), editable TEXT NOT NULL, updated_by INTEGER, updated_at TEXT NOT NULL);

CREATE TABLE jobs (
  id INTEGER PRIMARY KEY,
  lane TEXT NOT NULL CHECK (lane IN ('triage', 'improve')),
  dedupe_key TEXT NOT NULL,
  payload TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('queued', 'running', 'done', 'failed', 'cancelled')),
  attempts INTEGER NOT NULL DEFAULT 0,
  transient_retries INTEGER NOT NULL DEFAULT 0,
  lease_id TEXT, run_after TEXT NOT NULL, lease_until TEXT, last_error TEXT, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX jobs_live ON jobs(dedupe_key) WHERE state IN ('queued', 'running');
CREATE INDEX jobs_claim ON jobs(lane, state, run_after);

CREATE TABLE model_calls (
  id INTEGER PRIMARY KEY,
  caller TEXT NOT NULL CHECK (caller IN ('suggest', 'improve', 'context')),
  ticket_id INTEGER, model TEXT NOT NULL,
  input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL, at TEXT NOT NULL
);
