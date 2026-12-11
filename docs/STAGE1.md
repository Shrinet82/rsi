# Stage 1 results (2026-12-12)

**Verdict: Stage 1 is built and its exit check passes.** `uv run pytest tests` gives 132 passing tests (Stage 0 and 1), 92% line and branch coverage over `src/rsi`, `ruff` and `mypy` clean.

## Exit check
- `uv run python -m rsi.sim.runner --experiment-id smoke --arms A --seeds 101 --profile small --dataset tests/fixtures/tickets_small.jsonl --provider fake` writes 36 decisions, 16 overrides and 9 labels.
- Same command with `--provider bedrock` (real Nova Lite): 36 calls, about $0.001, 0 `needs_human`, 12 of 32 tickets joint-correct, 0 chatter false positives, 18 overrides, 10 labels. The real parsing and error code works end to end.

## What exists
- Config loader (`config.py`, four files under `config/`), interfaces, SQLite layer with append-only triggers, kill file.
- Ownership: team history, the seniority rule (`decide`, `submit_override`, `resolve`, `sweep`), label derivation with the one staleness function `current_labels`, the admin writer, the optimizer-input builder.
- Simulator: policy by version, dataset and per-seed sets with manifest and global primary audit blocks, weekly posting schedule, scripted human with keyed draws, shared scoring, chat adapter.
- Providers: Bedrock (with backoff and error mapping), fake, cache over the shared `calls` table, call and cost budget.
- Triage: prompt rendering (single pass), LLM classifier (retry once, `needs_human` set by code), service.
- Promoter: `init_bundle` and `record_outcome` (pointer move is Stage 3).
- Runner: daily loop steps 1 to 5 for arm A, day-atomic commits, resume by deterministic re-planning, CLI.

## Deviations from the plan text (all small; the plan was amended where noted)
- `ClassifyContext` has a `caller` field; `Classification` has an `errored` flag; `ModelResponse` carries token and cost fields; `OverrideEvent` carries an `override_id`; a `ScoreRow` dataclass exists. Plan section 4 updated for `caller`.
- `decisions.example_ids` stores a JSON list (as specified); arm B will fill it.
- Config tests live in `tests/stage1/test_smoke.py` (no separate file in the allowlist).
- `fake_codex.sh` and the Codex provider tests were not built (Bedrock is the default; Codex paths are amendments).
- `workers` defaults to 8 in the runner if absent from config; `providers.yaml` sets it.

## Not covered yet (by design)
Arms B, C, D, audits, the improvement loop, the freeze guard: Stages 2 and 3.
