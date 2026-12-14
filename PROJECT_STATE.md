# PROJECT STATE (read this first, update it at the end of every work block)

Last updated: 2026-12-13, Stage 5 (exploratory arm E), seed 1 done.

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
- `docs/research/STAGE0_codex_findings.md`, `docs/research/STAGE0_bedrock_findings.md`: measurements. `docs/research/STAGE0.md`: Stage 0 results.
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
- **Stage 0 is DONE** (2026-12-12). Results, hashes and the list of changes made after seeing data: `docs/research/STAGE0.md`. Q1 to Q4 and Q6 pass, Q5 (DSPy) dropped.
- Created in Stage 0: project setup (`pyproject.toml`, `uv.lock`, `.gitignore`), `data/` policy, team, chatter and bait files, `prompts/baseline.md`, `src/rsi/sim/dataset.py`, `research/scripts/build_dataset.py`, `research/spikes/`, `tests/stage0`, `tests/fixtures/tickets_small.jsonl`. `git init` done; **nothing committed**.
- Dataset: `data/tickets.jsonl` (8,578 records, git-ignored; rebuild with `uv run python research/scripts/build_dataset.py` from `data/raw/bugs.jsonl`).
- Settings chosen: Bedrock, Nova Lite classifier, Mistral Large 3 proposer, temperature 0, 8 workers (16 throttles), cost cap $25.
- Changed after seeing data (user can veto): Q1 bait threshold now at most 2 of 10; Q6 thresholds now relative; severity mapping rebalanced; baseline wording revised once.

- **Stage 1 is DONE** (2026-12-12): see `docs/research/STAGE1.md`. 132 tests pass, 92% coverage, ruff and mypy clean. Real Bedrock mini-episode works (36 calls, $0.001).
- Code layout: `src/rsi/{config,interfaces,db,kill}.py`, `ownership/`, `sim/`, `providers/`, `triage/`, `promoter/promote.py`; configs in `config/`; tests in `tests/stage0`, `tests/stage1`.
- Run: `uv run python -m rsi.sim.runner --experiment-id X --arms A --seeds 101 --profile small --dataset tests/fixtures/tickets_small.jsonl --provider fake|bedrock` (add `--reset` to rerun).

- **Stage 2 is DONE** (2026-12-12): arms B and D, `experiment/{stats,metrics,audit_reader,report}.py`, runner step 7 with the audit ledger, 176 tests, ruff and mypy clean. Pilot (real Bedrock, dev seed 101, 8 weeks): A 32.1%, B 32.9%, D 9.2% stream joint accuracy; cost $0.025; details and caveats in `docs/research/PILOTS.md`. Q6 passes narrowly (A pre-drift 30.0% vs bound 29.6%).
- Label yield is about 12 per week (baseline accuracy 0.32, not 0.55), so the 2-week gap limits attempts; cap of 6 will bind.

## Stage 3 is DONE and FROZEN (2026-12-12)
- Built: candidate checks, assemble, gate, pointer move, optimizer + templates, arm C attempts, headline code, freeze guard, report promotions; 272 tests, ruff and mypy clean.
- **Design change after the first pilot (user decided):** arm C = arm B's retrieved examples + the rewriting loop (the original C never beat the baseline). Pilot results and the injection check: `docs/research/PILOTS.md`. Pilot pass probability 0.0: C tracks B; rewriting adds nothing measurable.
- Frozen at git tag `prereg-v1`. Primary seeds 1 to 5 run only via: `uv run python -m rsi.sim.runner --experiment-id headline --arms A,B,C,D --seeds 1,2,3,4,5 --provider bedrock` (add `--resume` after a pause; no other flags). Verdict: `uv run python -m rsi.experiment.headline --experiment-id headline`. Report: `uv run python -m rsi.experiment.report --experiment-id headline`.
- **Stage 4 is the next and last build step: run, verdict, `docs/research/RESULTS.md`.** Do not change tracked files before the run starts (the guard needs a clean tagged tree).

## Stage 4 is DONE (2026-12-12): verdict **FAIL**
- 5 primary seeds complete (seed 2 resumed once after a Bedrock throttle pause). Full results, intervals, limits: `docs/research/RESULTS.md`.
- Post-drift audit: C minus A +2.0 points (p 0.114), C minus B -1.1 (p 0.946), C beat both on 0 of 5 seeds. Rewriting added nothing beyond retrieved examples (1 promotion in 30 attempts, no audit gain). B beat A on the whole stream on every seed.
- Total Bedrock spend about $3.5. Nothing pushed.
- Next (needs the user's yes, scope not widened): write-up, or Phase 2 items (see scope lock), or a sensitivity run on dev seeds.

## Stage 5 (exploratory, 2026-12-13): arm E evolves the retrieval settings
- Built and committed (plan section 10): settings genome, proposer (sees no ticket text), 300-ticket rank set, 1,000-ticket judge, explore- freeze path, comparison `rsi.experiment.explore_e`. Bedrock calls now go over us-east-1 and us-west-2 (quota is 200 requests a minute per region; us-east-2 blocked while the account is verified), 7 workers, about 438 calls a minute.
- Seed 1 only (the user asked to look at it before seeds 2 to 5): 6 attempts, all rejected; judge gains +1.2, -1.0, +0.4, +0.5, -1.5, -2.7 points. Settings never changed, so E behaved as B: audit post-drift E 38.0% vs B 38.7% (141 of 150 items scored the same). About 19,200 calls, $1.48.
- Resume seeds 2 to 5 only on the user's yes: `uv run python -m rsi.sim.runner --experiment-id explore-e --arms E --seeds 2,3,4,5 --provider bedrock` (about 46 minutes and $1.5 a seed).

## Diagnostic (2026-12-13, no model calls)
- Arm B post-drift audit: area 65.7%, priority 56.2%, joint 37.7%. Biggest single error: true P2 answered P3 (428 of 735 P2 items).
- Priority is learnable from text (TF-IDF logistic regression, 5-fold: priority 71.3% vs 48.7% majority; area 78.5%; joint 57.0%). Part of this may be style or era cues (37% of tickets have severity `--` or `N/A`, which map to P3).
- Learning curve of that text model (joint, 1,500 held-out tickets): 100 labels 18%, 200 27%, 500 38% (equal to the LLM arms), 1,000 46%, 2,000 51%, 4,000 56%. Our episodes give about 170 labels each, so the loops had too little data to beat the LLM: label volume is the bottleneck.
- Candidate lever (not approved yet): a hybrid that learns from accumulated corrections, gated, on a longer stream.

## Stage 6 (2026-12-13): arm H, gated hybrid of B and a learner from corrections
- Built and committed (plan section 11, commit `f06a546`). Not yet frozen (`prereg-v2` tag not made).
- Pilot, dev seed 101, `long` profile (45 weeks, about 4,770 stream tickets): 21,565 calls, $1.61, about 70 minutes.
- H promoted once (2027-05-30, 709 labels, thresholds 0.65/0.65, judge +3.1 points, p 0.002). The other 11 attempts were rejected: rank-set gains of 2 to 5 points did not hold on the judge set (-0.6 to +1.8).
- Stream joint accuracy: B 42.5%, H 44.4%, D 34.8%. Last 500 tickets: B 41.4%, H 46.3%, D 40.1%. Audit (150 items each): pre-drift B 54.7% / H 59.3%; post-drift B 49.3% / H 53.3%.
- The learner overrode priority on 21% of tickets and area on 1%.
- One seed with 150-item audits: suggestive, not evidence. Pass Rule needs +4 points mean over 5 seeds.
- Offline replay of the pilot (no model calls; B's stored LLM answers plus H's corrections; 2,438 post-drift stream tickets). The current learner gives +2.9 points post-drift, matching the real run (H 47.4% vs B 44.3%, +3.1). The 150-item audit's +4.0 was partly luck.
  - Dropping or down-weighting pre-drift corrections makes it worse (+0.7 to +1.0): volume beats freshness.
  - The area learner is weak after the drift (44.8% vs the LLM's 72.2%), so area is not a lever.
  - Expected 5-seed gain is about +3, below the +4 bar. Estimated chance of passing is about 25%.
- Next, only on the user's yes: tag `prereg-v2` on a clean tree, then `uv run python -m rsi.sim.runner --experiment-id hybrid --arms B,D,H --seeds 1,2,3,4,5 --profile long --provider bedrock` (about 6 hours, about $8).

## Stage 7 (2026-12-13): product cleanup and GitHub release
- Arm H is now the product: the `rsi` command-line tool (`src/rsi/app.py`, `src/rsi/cli.py`, tests in `tests/product`), checked once against real Bedrock.
- Research and process files moved to `docs/research/`, `docs/process/` and `research/`. Added `README.md`, `LICENSE` (MIT) and `docs/research/HYBRID.md`.
- The user chose a public repo with the full history. The 5-seed hybrid run was not done (the user chose to present the pilot).

## Stage 8 (2026-12-13): self-hosted agentic ticket system, Go service + Python brain
- Design: `docs/process/product_design.md` Draft 3 (after goldfish rounds 1 and 2: `goldfish_review_product.md`, `_r2.md`). The user chose Go + Python brain, then "Draft 3, then build".
- Milestone 1a DONE: Go 1.27 server skeleton in `server/` (config, store with migrations and backups, web with Host check and CSP, `/healthz`), `deploy/` (distroless image of 16.9 MB, compose), CI (`.github/workflows/ci.yml`), `Makefile` (Go runs in Docker; the host has Go 1.18).
- Milestone 1b DONE: `server/internal/auth` (argon2id with a 2-hash cap, setup/one-time tokens, sessions with idle and absolute expiry and rotation at login, CSRF and Origin checks, login throttling, client IP via trusted proxies), setup/login/logout pages, the setup link logged at start and `rsi-server setup-link`. Verified end to end in Docker; CI smoke signs in. The common-password list is hand-written (12+ character patterns) instead of a SecLists download.
- Milestone 2 DONE: `rsi.triage.core` ticket mode and per-call usage; `rsi.brain` (settings from env, corpus pushed by the server with new retriever/learner per version, suggest with the error table, the section 7 gate in a worker process, FastAPI with bearer auth and FastAPI telemetry auto-config off); `deploy/Dockerfile.brain` (770 MB, larger than the 450 MB estimate); Go client `server/internal/brain` with the error classification; CI runs Python 3.10 and 3.12, and a Go contract test against the real brain image. Three real Bedrock suggestions were right ($0.000016 each).
- Milestone 3 DONE: migration 0002 (areas, tickets, links, comments, events); `server/internal/tickets` (optimistic versions with 409 on stale edits, one event per changed field, links readable from both sides, LIKE search with escaped wildcards and RSI-n lookup, My work, area rename/archive bumps corpus_version); pages for My work, Tickets (filters, pager, separate empty and no-results states), New ticket, Ticket (safe Markdown, activity timeline, comments, properties, links), Areas (admin only), designed with the tastemaker skill (`.tastemaker/style-lock.md`: technical mood, light and dark palettes checked for contrast, dense app shell). The anti-slop, motion and coherence scans pass; checked in the browser at phone width and measured at 1180 px.
- Redesign (2026-12-14): the user rejected the first look. Researched current trackers (Linear 2026, Plane 2026, Huly), built three directions, and the user picked A "Warm quiet": warm greys, a dimmed sidebar with areas, borderless rows with status icons and priority bars, property pills under the title that save on change (tiny self-hosted app.js, forms still work without it), activity tabs. Checked in the browser at desktop and phone width.
- Milestone 4 DONE: migration 0003; `server/internal/jobs` (durable queue: leases, fencing, reaper, retries that do not count throttling); `server/internal/learning` (triage through the brain with corpus push and the error table, section 6 review rules, 14-day revisions, the gate trigger and improve attempts with promotion); Review page (Accept, Save, Dismiss with a reason, blind reviews), Learning page (progress, trust in plain words, attempts, monthly cost), the suggestion card on the ticket page, a banner when triage is paused. Gate numbers kept as designed, with `RSI_GATE_MIN_FRESH` (default 100). Verified end to end in Docker with the brain's dry-run provider. Blind-row gain on the Learning page deferred to milestone 5.
- Milestone 5 DONE: `server/internal/users` (invites and password links shown once, roles, deactivation, last-admin rule, sessions end on every change), Settings tabs (Areas, People, Background jobs with Retry), `rsi-server restore`, `deploy/install.sh` (non-interactive, generates the brain token), `deploy/docker-compose.release.yml` (GHCR images pinned by RSI_VERSION), `.github/workflows/release.yml` (tests, then amd64+arm64 images on `v*` tags), `docs/INSTALL.md`, README rewritten for the product. Verified in Docker (invite join, backup, restore). v1 is feature-complete.
- Next: tag `v0.2.0` to publish images (needs the user's yes), then v1.1 (context agent with MCP, historical import, blind-row gain).

## Open items for the user
- Gate power at team scale (review r2 M6): settle the numbers before milestone 4.
- Never push unless asked.
