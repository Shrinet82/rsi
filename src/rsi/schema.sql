-- Per-(arm, seed) database. Append-only tables get triggers from db.py:
-- messages, decisions, overrides, override_resolutions, labels, label_uses, scores, promotions, audit_log.
-- Mutable: assignments, episodes, improvement_runs.
CREATE TABLE IF NOT EXISTS messages (
  message_id TEXT PRIMARY KEY,
  thread_id TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL, posted_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
  decision_id TEXT PRIMARY KEY,
  message_id TEXT NOT NULL UNIQUE REFERENCES messages(message_id), sim_time TEXT NOT NULL,
  prompt_ref TEXT NOT NULL,
  prompt_hash TEXT NOT NULL,
  policy_version INTEGER NOT NULL,
  is_ticket INTEGER,
  area TEXT, priority TEXT, owner TEXT,
  needs_human INTEGER NOT NULL DEFAULT 0,
  example_ids TEXT,
  call_id TEXT);
CREATE TABLE IF NOT EXISTS assignments (
  message_id TEXT PRIMARY KEY REFERENCES decisions(message_id),
  area TEXT, priority TEXT, owner TEXT,
  set_by_actor TEXT NOT NULL, set_by_rank INTEGER NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS overrides (
  override_id TEXT PRIMARY KEY, message_id TEXT NOT NULL REFERENCES decisions(message_id),
  actor TEXT NOT NULL, actor_rank INTEGER,
  set_by_actor_at_time TEXT, set_by_rank_at_time INTEGER, sim_time TEXT NOT NULL,
  new_area TEXT, new_priority TEXT, new_owner TEXT,
  reason TEXT NOT NULL CHECK (reason IN ('bot_wrong','person_unavailable','load','context_changed','other')),
  outcome TEXT NOT NULL CHECK (outcome IN ('applied','contested','rejected')));
CREATE TABLE IF NOT EXISTS override_resolutions (
  override_id TEXT PRIMARY KEY REFERENCES overrides(override_id),
  resolved_by TEXT, resolver_rank INTEGER, sim_time TEXT NOT NULL,
  resolution TEXT NOT NULL CHECK (resolution IN ('applied','denied','expired')));
CREATE TABLE IF NOT EXISTS labels (
  label_id TEXT PRIMARY KEY, message_id TEXT NOT NULL UNIQUE REFERENCES decisions(message_id),
  last_override_id TEXT NOT NULL REFERENCES overrides(override_id),
  final_area TEXT NOT NULL, final_priority TEXT NOT NULL,
  policy_version INTEGER NOT NULL, eligible_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS improvement_runs (
  run_id TEXT PRIMARY KEY, attempt INTEGER NOT NULL, started_sim_time TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','promoted','rejected','halted','failed','interrupted')),
  labels_in_input INTEGER, calls_made INTEGER);
CREATE TABLE IF NOT EXISTS label_uses (
  label_id TEXT NOT NULL REFERENCES labels(label_id), run_id TEXT NOT NULL REFERENCES improvement_runs(run_id),
  PRIMARY KEY (label_id, run_id));
CREATE TABLE IF NOT EXISTS promotions (
  promotion_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES improvement_runs(run_id),
  from_bundle TEXT NOT NULL, to_bundle TEXT, candidate_id TEXT, variant TEXT,
  gate_a_scores TEXT,
  gate_b_gain REAL, gate_b_p REAL,
  status TEXT NOT NULL CHECK (status IN ('promoted','rejected','halted','failed')),
  reason TEXT, sim_time TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scores (
  score_id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('stream','audit','gate_a','gate_b')),
  set_name TEXT NOT NULL,
  prompt_ref TEXT NOT NULL,
  run_id TEXT, message_id TEXT NOT NULL, policy_version INTEGER NOT NULL,
  is_chatter INTEGER NOT NULL, truth_area TEXT, truth_priority TEXT, truth_owner TEXT,
  pred_is_ticket INTEGER, pred_area TEXT, pred_priority TEXT, pred_owner TEXT, needs_human INTEGER NOT NULL,
  area_ok INTEGER, priority_ok INTEGER, owner_ok INTEGER, joint_ok INTEGER, false_positive INTEGER, sim_time TEXT NOT NULL,
  UNIQUE (kind, set_name, prompt_ref, message_id));
CREATE TABLE IF NOT EXISTS episodes (
  episode_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL, arm TEXT NOT NULL, seed INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','paused','done','failed')),
  sim_position TEXT,
  requests_issued INTEGER NOT NULL DEFAULT 0, calls_made INTEGER NOT NULL DEFAULT 0,
  dataset_hash TEXT, git_commit TEXT, model TEXT, provider_version TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
  entry_id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, sim_time TEXT,
  actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_overrides_message ON overrides(message_id);
CREATE INDEX IF NOT EXISTS idx_scores_set ON scores(kind, set_name);
