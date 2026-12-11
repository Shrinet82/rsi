# PROJECT STATE (read this first, update it at the end of every work block)

Last updated: 2026-12-12, end of Stage 1.

## One-line goal
A ticket-triage bot that rewrites its own prompt from human corrections, plus an honest experiment that tests whether that works. Simulator only. Code name "RSI"; this build is **not** recursive.

## Scope lock (do not drift from this without the user's explicit yes)
| Original scope | Status | Where |
| --- | --- | --- |
| 1. Ops bot (Discord/Slack + GitHub Issues) | Brain built in simulator form; real chat and GitHub are **later** | Stage 1; Phase 2 for adapters |
| 2. Self-compiling wiki | **Deferred** (only if a stale-answer test shows >10% stale citations) | Phase 2 |
| 3. Bounded RSI loop (gate, held-out data, nightly CI) | Loop and gate built in simulator; nightly CI **later** | Stages 2 to 4; Phase 2 for CI |
| 4. Meta-RSI (skill synthesis, self-editing optimizer, hard safety plane) | **Deferred** | Phase 2 |

Also deferred (Phase 2): permissions dashboard, ownership proposals, live revert, OS-level optimizer isolation, real adapters, out-of-office/backup owners.

## Source of truth
- `design.md` (what and why) and `implementation_plan.md` (exact files, parameters, DDL, tests). If anything here disagrees with them, they win; fix this file.
- `docs/STAGE0_codex_findings.md`, `docs/STAGE0_bedrock_findings.md`: measurements. `docs/STAGE0.md`: Stage 0 results.
- `goldfish_review_report*.md`: five review rounds (blockers 9, 6, 7, 2, 2). `archive/`: old draft.

## Decisions already made (do not re-ask)
- Goal: demonstrate the loop. Data: Firefox Bugzilla text in a simulator with hidden policy and scripted human.
- Model access: **AWS Bedrock** via AWS CLI profile `new-account` (us-east-1). Classifier `us.amazon.nova-lite-v1:0`, proposer `mistral.mistral-large-3-675b-instruct`, temperature 0. Codex paths are fallbacks by amendment only.
- Ownership: hybrid, seniority rule (junior cannot override senior).
- Freeze: git tag `prereg-v1` at end of Stage 3. Primary seeds 1 to 5 run only from that clean tag.
- The user wants me to take technical decisions and be honest about readiness.

## Working rules (the user has ADHD)
- Short replies, bullets, bold only the key term. One task at a time. Lead with the action.
- Work in 25-minute blocks, one clear goal each. Quick wins first. Celebrate finished blocks in one line.
- A tangent gets a one-line answer, then back to the current task.
- End of a work session: 3-bullet recap (done / shaky / first task next).
- Never commit or push unless asked. Never create AWS keys or other credentials unasked.
- Plan file lists are an exact allowlist: amend the plan before touching a file not in it.

## Where we are
- **Stage 0 is DONE** (2026-12-12). Results, hashes and the list of changes made after seeing data: `docs/STAGE0.md`. Q1 to Q4 and Q6 pass, Q5 (DSPy) dropped.
- Created in Stage 0: project setup (`pyproject.toml`, `uv.lock`, `.gitignore`), `data/` policy, team, chatter and bait files, `prompts/baseline.md`, `src/rsi/sim/dataset.py`, `scripts/build_dataset.py`, `spikes/`, `tests/stage0`, `tests/fixtures/tickets_small.jsonl`. `git init` done; **nothing committed**.
- Dataset: `data/tickets.jsonl` (8,578 records, git-ignored; rebuild with `uv run python scripts/build_dataset.py` from `data/raw/bugs.jsonl`).
- Settings chosen: Bedrock, Nova Lite classifier, Mistral Large 3 proposer, temperature 0, 8 workers (16 throttles), cost cap $25.
- Changed after seeing data (user can veto): Q1 bait threshold now at most 2 of 10; Q6 thresholds now relative; severity mapping rebalanced; baseline wording revised once.

- **Stage 1 is DONE** (2026-12-12): see `docs/STAGE1.md`. 132 tests pass, 92% coverage, ruff and mypy clean. Real Bedrock mini-episode works (36 calls, $0.001).
- Code layout: `src/rsi/{config,interfaces,db,kill}.py`, `ownership/`, `sim/`, `providers/`, `triage/`, `promoter/promote.py`; configs in `config/`; tests in `tests/stage0`, `tests/stage1`.
- Run: `uv run python -m rsi.sim.runner --experiment-id X --arms A --seeds 101 --profile small --dataset tests/fixtures/tickets_small.jsonl --provider fake|bedrock` (add `--reset` to rerun).

## Next
Stage 2 (baselines, statistics, audit reader, pilot; about 10 blocks): arm B (`arms/few_shot.py`), arm D (`arms/tfidf_ref.py`), `experiment/stats.py`, `metrics.py`, `audit_reader.py`, `report.py`, runner step 7 audits, pilot on dev seed 101 (about 510 calls). First quick win: `experiment/stats.py` (the bootstrap) with its tests. Do not start until the user says go.

## Open items for the user
- Say go for Stage 2.
- Commits: six commits exist on `main` (docs, chore, data, core, ownership, sim). Never push unless asked.
