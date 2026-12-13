# Goldfish Review Report (Product Design, Round 2)

**Target:** `/home/shrinet82/projects/RSI/docs/process/product_design.md` (Draft 2, whole document, L1-L360). Context (read-only): the round-1 review `docs/process/goldfish_review_product.md`, `README.md`, `pyproject.toml`, `uv.lock`, and under `src/rsi/`: `app.py`, `arms/hybrid.py`, `arms/few_shot.py`, `triage/core.py`, `triage/prompt.py`, `providers/bedrock.py`, `experiment/stats.py`. Reviewers also read `interfaces.py`, `ownership/team.py`, `cli.py`, `tests/product/test_app.py` and `tests/stage1/test_architecture.py` to check claims.
Line references: `L` = Draft 2 of product_design.md. Code references are `file:line` under `src/rsi/`. Round-1 ids (B1-B6, M1-M15) refer to `goldfish_review_product.md`. The synthesizer re-checked the jobs DDL (L120 vs L163), the section 6 split (L155-L162) and the ticket-prompt claim (L74) against the text. Claims about Go modules, modernc.org/sqlite DSN syntax and botocore versions come from the reviewers' knowledge (no network access) and were not checked online.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-zoom-out` | completed |
| `egm-implementation-readiness` | completed |
| `egm-codebase-details` | completed |
| `egm-comprehension` | completed |

## Summary

* Blockers: 5 (B1, B2, B4, B5 block milestone 2; B3 is in migration 0001, so it blocks milestone 1; B2 also blocks milestone 4). Majors: 19. Nits: about 15 (grouped).
* **Overall verdict: NOT READY.** All five reviewers returned NOT READY.
* Round-1 fix status (section 15 checked against mechanisms, not claims): **3 fixed, 18 partly fixed, 0 not fixed** (table below).
* Draft 2 is real progress, and reviewers agreed on what is now sound:
  * Go as the only writer;
  * suggest-only v1 with explicit Accept / Save / Dismiss;
  * `UNIQUE (ticket_id, ticket_version)` for triage idempotency;
  * lanes;
  * MCP servers from a file only, comment-only agent, no image loads;
  * SSE removed;
  * the auth basics: hashed sessions, `Secure` from `RSI_BASE_URL`, trusted proxies, hashed setup token.
* Verified as accurate: `label_id = "t" + id` is enough for `triage/core.py:46`, though gate-row order becomes lexicographic. Cross-fit with 5 folds, alpha 0.05, a +2-point minimum, 2,000 resamples and a one-sided bootstrap match `app.py:277-308` and `stats.py:18-37`. "331 tests" is correct today. numpy 1.26.4, scikit-learn 1.5.2 and scipy 1.15.3 have cp312 wheels. The $20 budget arithmetic matches `app.py:75`.
* The new problems sit at the seams of the new shape:
  * the unwritten brain contract (B1);
  * a gate rule that contradicts itself and the code (B2);
  * a DDL that breaks its own single-flight rule (B3);
  * a dependency plan uv cannot resolve (B4);
  * a "ticket prompt" that today's validator rejects (B5).

---

## Round-1 findings: fix status

| Round-1 finding | Draft 2 claim | Status | Reason (mechanism check) |
| --- | --- | --- | --- |
| B1 biased corrections, auto-mode silence | section 5 | **partly** | Fixed: suggest-only, explicit review with both fields, `kind`. Still open: Accept overwrites fields set at creation (L146 vs L148); ticket-page edits during an open suggestion are undefined; the pre-fill rule contradicts itself (L142 vs L149); the 14-day rule is ambiguous; habit bias still reaches the gate (M7, M8). |
| B2 no mapping from `rsi.app`; integer ids | sections 3, 12 | **partly** | The mapping table, text rule and `label_id` exist. Missing: the DB-to-`Team` adapter, the env-to-settings map, the gate-row query (`pred_is_ticket`), frozen text, and a ticket-prompt frame. "rsi-lite unchanged" contradicts the new gate (B2, B5, M3, M16). |
| B3 tool use vs `ModelProvider`; Bedrock API key | sections 10, 11 | **partly** | Moving the agent to Go removes the interface problem. The boto3 >= 1.39 "own lock group" cannot be resolved against `pyproject.toml:14` (B4). |
| B4 MCP safety | section 11 | **fixed** | v1.1 only. File-only servers, `RSI_MCP_*` secrets, allowlist, comment-only output and no image loads are mechanisms. Tool-argument validation, SSRF and private ranges, and `tool_calls` DDL are owed in v1.1. |
| B5 job leases and idempotency | section 7 | **partly** | Leases, heartbeat and triage UNIQUE exist. The `dedupe_key` UNIQUE breaks single-flight (B3). Also missing: a reaper, fencing, attempts arithmetic, a timeout below the provider's worst case, and forever-retries on paused credentials (M4, M5). |
| B6 no DDL, routes, files, pins, tests | sections 4, 8, 12, 13 | **partly** | DDL and routes exist. Missing: the FTS5 table, rate-limit storage, route roles and request/error schemas, the brain contract, an exact file list, versions, and tests written as cases (M12, M15). |
| M1 M1 too large, setup last | section 14 | **partly** | The order is fixed (login and Docker first). The size is still about 2x the estimate, and the release candidate has no invites (M10). |
| M2 premature scope, no alternatives | section 1 | **partly** | Scope is cut and MCP and chat are deferred. The alternatives rest on "the user chose". Cold-start import was dropped silently. Speculative items remain (M18). |
| M3 is_ticket / needs_human | section 3 | **partly** | The policy is stated. It conflicts with `core.py:15-33` (three required keys) and `core.py:57-58` (errors swallowed), and the needs_human scoring is misstated (B5, M16). |
| M4 repeated testing, single-flight | section 6 | **partly** | The fresh-judge idea is right. The rule contradicts itself, the trigger can loop, there is a cross-fit leak, multiplicity is not addressed, and power is low (B2, M6). |
| M5 SQLite details | sections 2, 7 | **partly** | One writer pool exists. Still wrong or missing: `_txlock=immediate` on the read pool, busy_timeout syntax, `foreign_keys`, cross-container WAL and `-shm`, and `exec` subcommands as second writers (M1, M12). |
| M6 one lane; cache rebuilds | sections 7, 2 | **partly** | The lanes are real. `corpus_version` does not reach the id-keyed caches, misses events and races. The brain's own concurrency is unspecified (M3, M17). |
| M7 auth behind a proxy, tokens | section 9 | **partly** | Missing: revocation on deactivation, password change or role change; last-admin protection; the reset route; rate-limit storage; a use for `RSI_SECRET_KEY` (M11, M13). |
| M8 CSRF vs API tokens; no API | sections 8, 9 | **partly** | The bearer vs CSRF rule is clear and the API is listed. Login-form CSRF and the CSP vs htmx indicator styles are still open (M13). |
| M9 Docker traps | section 10 | **partly** | Keys are generated and credential options listed. `curl \| sh` prompts are broken, there is an unpinned fetch from `main`, and volume UID, port, healthcheck binary and restore are missing (M14). |
| M10 SDK runtime, pins, Python EOL | section 12 | **partly** | 3.12 for the brain. No versions are given, the lock plan is infeasible, and Go 1.23 is end of life (B4, M15). |
| M11 state machines, events, Q1/Q2 | section 4 | **fixed** | Residual: `events.old`/`new` formats, a role per transition, and Q2 recorded only in the section 15 table (Nits). |
| M12 overstated fixes | section 15 | **partly** | Every id is listed, but most "fixed" entries are partly fixed, and the earlier UI review's open majors are still not tracked (M19). |
| M13 cost controls | sections 7, 11 | **partly** | `model_calls` and a budget exist. The classifier drops cost (`core.py:56-63`), spend after a Go timeout is lost, and the budget check point is not placed (M5, M16). |
| M14 SSE contract | section 8 | **fixed** | SSE removed; htmx polling. |
| M15 undefined terms, related, first run | sections 3, 8, 9 | **partly** | "Possibly related" is deferred and first run is defined. There is no glossary, the "proposes assignee" contradiction remains (L14), and empty states are undefined (M19). |

---

## Blockers

### B1. The brain HTTP contract is unspecified, but milestone 2 ends with "the contract test" - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-comprehension` (Blocker); `egm-codebase-details`, `egm-zoom-out` (Major, as parts)
* **Affected Scope:** L42-L47, L53-L55, L75, L108, L123, L157, L182, L185, L314, L322; `triage/core.py:56-64`, `app.py:224-228`, `providers/bedrock.py:98-104`
* **Discrepancy Description:** Only route names, `schema_version`, `corpus_version`, a 409, a 503 with `{"retry_after": s}` and a bearer token are given. Undefined:
  * **Suggest request:** whether Go sends `ticket_id` only (the brain reads text) or the text plus `ticket_version`. If the brain reads the text itself, it may read a newer version than the job's `ticket_version`, and Go stores the answer under the wrong version.
  * **Suggest response:** the fields that fill `suggestions` (`needs_human`, `llm_*`, `from_learner` encoding, `p_*`, `settings_json`, `cost_usd`), and the per-call usage that Go needs for `model_calls`. The brain makes the calls but "writes nothing".
  * **Improve response:** it must return the exact judge (and rank) correction ids, sizes, the `current` settings compared against, the candidate, gain and p. Without them, Go cannot mark `judged_in` on exactly the rows that were judged. Corrections can change between the brain's read and Go's write (14-day edits).
  * **Go's improve transaction:** `UPDATE corrections SET judged_in=? WHERE ticket_id IN (...) AND judged_in IS NULL`, aborting on a row-count mismatch, plus a compare-and-set on the active `trust_settings` id before inserting a new one. Without these, "the attempt row and the judged_in marks in the same transaction" (L182) gives neither idempotency nor consistency.
  * **Error codes:** 401, 404 (unknown ticket), 422, 500, and for each one whether it counts as an attempt.
* **Rationale & Recommendation:** Add a contract appendix: one JSON schema (or pydantic models plus Go structs) per endpoint, a status-code table with "counts as attempt?" and "global pause?" columns, and the snapshot rule (what the brain reads, and in which transaction). Make the contract test at L314 assert every field.

### B2. The section 6 split rule contradicts itself, its trigger and the code it claims to keep - Severity: Blocker
* **Reviewer Lens:** all five
* **Affected Scope:** L68, L151, L155-L162, L284, L311, L313; `app.py:79-80`, `app.py:263-274`, `app.py:105-108`, `tests/product/test_app.py:56-68`
* **Discrepancy Description:**
  * **Self-contradiction.** L155 says the judge set is *every* correction with `judged_in` null, at least 80. L156 says 40% of those same new rows go to rank while fewer than 120 older rows exist. Both cannot hold.
  * **Worked cases.** Whether "at least 80" is checked before or after the move is unstated:
    * 0 old / 100 new: judge 100 (before the move) or 60 (after, which fails).
    * 50 old / 90 new: judge 90 or 54.
    * 300 old / 80 new: judge 80 (the only unambiguous case).
  * **Trigger.** The automatic trigger at "80 unjudged" (L161) therefore launches attempts that must fail whenever fewer than 120 older rows exist. Getting 80 judge rows needs about 134 new rows.
  * **Undefined details:**
    * which 40% (the seed; today it is `cfg.seed + len(rows)`, `app.py:267`);
    * whether rank rows drawn from new ones stay `judged_in` null. If they do, they are "fresh" next time although an earlier attempt's ranking used them, which contradicts L158;
    * whether skipped, no-candidate (`app.py:273-274`) or crashed attempts mark rows.
  * **"Unchanged in logic" (L151) is false.**
    * Today there is a 60-row total minimum and a fresh random 40/60 split per call (`app.py:79-80`, `app.py:263-269`).
    * There is no persistent judge state and no 80 or 120 keys in `DEFAULTS`, which also falsifies L68.
    * If rsi-lite calls the new improve, `test_app.py:56-68` breaks: 100 corrections give a 60-row judge set, so the result is "skipped", not "promoted". If rsi-lite keeps the old split, the gate is forked, not extracted.
* **Rationale & Recommendation:**
  * Write the rule as numbered pseudo-code:
    1. count fresh rows;
    2. draw the rank sample (seed);
    3. check the judge minimum;
    4. say which rows get marked.
  * Set the trigger to match, for example fresh >= ceil(80 / 0.6) while old rows < 120.
  * Put the three worked cases in the doc and in the L311 test.
  * Retitle section 6 as a change of row selection (the statistics are unchanged).
  * List the new config keys and their env names.
  * State whether rsi-lite keeps the old split, and correct L313.

### B3. `jobs.dedupe_key` is UNIQUE across all rows, which breaks single-flight improve and re-triage - Severity: Blocker (migration 0001)
* **Reviewer Lens:** `egm-implementation-readiness` (Blocker); `egm-design`, `egm-comprehension` (Major)
* **Affected Scope:** L120, L134, L163, L181
* **Discrepancy Description:**
  * `dedupe_key TEXT NOT NULL UNIQUE` (L120) has no state condition. After the first `improve` job reaches `done` or `failed`, no second `improve` row can ever be inserted. L163's "while queued or running" needs a partial index.
  * The triage key format is never given. If it is `triage:{ticket_id}`, the re-triage after an edit (L134) is impossible.
* **Rationale & Recommendation:**
  * Use `CREATE UNIQUE INDEX jobs_dedupe_live ON jobs(dedupe_key) WHERE state IN ('queued','running')` and enqueue with `INSERT ... ON CONFLICT DO NOTHING`.
  * Specify the key formats: `triage:{ticket_id}:{version}`, `improve`, `context:{ticket_id}:{request_id}`.

### B4. The "brain lock group" with boto3 >= 1.39 cannot be resolved by uv as described - Severity: Blocker (milestone 2)
* **Reviewer Lens:** `egm-implementation-readiness` (Blocker); `egm-codebase-details`, `egm-zoom-out` (Major)
* **Affected Scope:** L243, L296-L298; `pyproject.toml:7`, `pyproject.toml:14`, `pyproject.toml:20-28`, `pyproject.toml:46`; `uv.lock:3`, `uv.lock:15-30`
* **Discrepancy Description:**
  * `boto3==1.35.49` is a base `[project]` dependency. uv makes one universal lock per project, and dependency groups are added on top of the base dependencies, so a group needing boto3 >= 1.39 is unsatisfiable. `[tool.uv] conflicts` cannot override a base pin.
  * The lock is `requires-python ==3.10.*` with cp310-only wheels, so widening to `<3.13` means a full re-lock.
  * Not given:
    * versions for boto3 ("a 2026 boto3"), fastapi and uvicorn;
    * the brain image's `uv sync` command;
    * which boto3 the 331 tests run against on 3.12;
    * whether mypy's `python_version` changes.
* **Rationale & Recommendation:** Pick one of three options:
  * (a) Drop `AWS_BEARER_TOKEN_BEDROCK` from v1. Access keys and a profile work on 1.35, and the split disappears. This is the simplest option.
  * (b) Move boto3 into two conflicting extras (`research` ==1.35.49, `brain` ==1.3x.y) declared under `[tool.uv] conflicts`.
  * (c) Give the brain its own uv project.

  Then give exact versions, the CI matrix (3.10 plus research, 3.12 plus brain, and which suites run in each) and the Docker install command.

### B5. The "ticket prompt" fails today's validator, and provider errors are swallowed before they can become a 503 - Severity: Blocker (milestone 2)
* **Reviewer Lens:** `egm-implementation-readiness` (Blocker); `egm-codebase-details`, `egm-design`, `egm-zoom-out` (Major)
* **Affected Scope:** L67, L73-L76, L130; `triage/core.py:12`, `triage/core.py:15-33`, `triage/core.py:57-58`; `app.py:46-50`; `triage/prompt.py:61-62`; `arms/hybrid.py:104-106`
* **Discrepancy Description:**
  * **The prompt and the validator disagree.**
    * `triage_schema` requires `is_ticket`, and `valid_answer` demands exactly `{is_ticket, area, priority}` (`core.py:15-33`).
    * `RETRY_HINT` says "the three keys" (`core.py:12`).
    * An answer with only area and priority is always invalid, so every ticket would become `needs_human`.
    * The prompt row is "seeded from the generic template in `rsi.app`" (L67), which is a chat-sorting prompt that asks for `is_ticket` (`app.py:47-49`).
    * No ticket-prompt frame, two-key schema or validator exists. Changing `core.py` touches research code covered by the 331 tests.
  * **Provider errors never surface.** `LLMClassifier` catches `ProviderError` and returns `Classification(errored=True, needs_human=True)` (`core.py:57-58`). Unless the brain checks `errored`, L75 ("never stored as a suggestion") is false. Errored calls become needs_human rows, which L76 then counts in the gate.
  * **Gate rows.** `joint_oks` needs `pred_is_ticket` (`hybrid.py:104`), which `suggestions` does not have. Needs_human rows score 0 under every setting. They are dead rows that still count toward the minimum, not "LLM-wrong" rows the learner can fix (L76 misstates this).
* **Rationale & Recommendation:**
  * Give the ticket prompt text verbatim (fixed frame plus editable region).
  * Specify the `core.py` change, for example `LLMClassifier(..., require_is_ticket=False)` with its schema, validator and retry hint, plus tests.
  * The brain checks `errored` and maps it to 503.
  * State `pred_is_ticket = 1` for v1 gate rows, and whether needs_human rows count toward the judge minimum.

---

## Majors

### M1. Two containers sharing one WAL file have unstated requirements; `mode=ro` is underspecified - Severity: Major (decide before milestone 1)
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-codebase-details`, `egm-zoom-out`
* **Affected Scope:** L46, L50, L53, L57-L58, L247, L285
* **Discrepancy Description:**
  * **The `-shm` file.** WAL readers share memory through `-shm`. A `mode=ro` connection still opens `-shm` read-write when it can.
    * If the brain runs as a different UID (for example a distroless nonroot 65532 vs a python user), or the volume is mounted `:ro`, SQLite falls back to read-only shm.
    * That fallback needs `-wal` and `-shm` to already exist. It fails with `SQLITE_READONLY_CANTINIT` / `RECOVERY` / `CANTOPEN` when the brain starts before the server or after a clean shutdown.
  * **Unstated constraints:**
    * one host, a local volume driver, and no NFS, CIFS or Docker Desktop virtiofs / gRPC-FUSE;
    * a single server replica;
    * `immutable=1` must be forbidden (it skips locking, so reads can be torn);
    * the brain's `busy_timeout` is not a URI parameter in Python; use `sqlite3.connect(uri, uri=True, timeout=5)`.
* **Rationale & Recommendation:**
  * Run both images with the same UID and GID.
  * Mount `/data` read-write for the brain and rely on the `mode=ro` URI.
  * `/v1/health` fails until the database and `meta` are readable.
  * Add a CI test that opens the database from both containers.
  * Add these limits to a Risks section.
  * Reviewers (`egm-zoom-out`, `egm-design`) also proposed a stateless brain: Go sends the rows, or pushes the corpus on a 409 `corpus_needed`. That removes the shared volume, the UID trap and the schema coupling. Weigh it in the alternatives (M18).

### M2. `schema_version` is overloaded and has no upgrade-order rule; a 409 counts as an attempt - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-comprehension`
* **Affected Scope:** L55, L118, L185-L186, L248, L274, L314
* **Discrepancy Description:**
  * `meta.schema_version` (the migration number) and the request's `schema_version` share a name. What the brain compares against is not stated.
  * If the two are the same number, every Go migration forces a lockstep brain release.
  * Not stated:
    * that each migration is one transaction;
    * that table rebuilds (adding `'connector'` to a CHECK, L274) invalidate the brain's prepared statements.
  * A 409 falls under "other errors count" (L186), so a version skew during an upgrade fails the whole triage backlog after 3 attempts.
* **Rationale & Recommendation:**
  * Add a separate `brain_contract_version`.
  * The brain reads `meta.schema_version` in the same read transaction as its data and accepts a declared range.
  * A 409 pauses triage without counting attempts and shows a banner.
  * The server migrates before it calls the brain.

### M3. `corpus_version` caching does not reach the code's caches, misses events and races - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L54, L70, L118, L130, L134, L147; `arms/hybrid.py:55-58`, `arms/few_shot.py:29-37`, `app.py:98`, `app.py:191`, `app.py:194`, `app.py:293`
* **Discrepancy Description:**
  * **Id-keyed caches.** `Learner.fit` caches on sorted label ids, and `Retriever` caches on label ids and copies the label dicts. A correction edited in place (14-day rule) keeps its id, so a kept instance serves stale labels. "Changed version means refit" holds only if the brain builds new objects.
  * **Events that change the label view without a bump:**
    * title or body edits to an already-corrected ticket (re-triage stops at L134, but the text the learner and gate read changes; today the text is frozen at triage, `app.py:98`, `app.py:293`);
    * area rename or archive (`app.py:194` drops the rows);
    * backup restore (the counter goes back, so old keys match new content).
  * **Race.** Go sends version N while the brain reads corrections at a later snapshot.
* **Rationale & Recommendation:**
  * Bump `corpus_version` in the same transaction as every write that changes the label view.
  * The brain reads `meta.corpus_version` and the corrections in one read transaction, keys its cache on what it read plus a database UUID in `meta`, and builds a new Learner and Retriever per version.
  * Freeze the triaged text (or its hash) in `suggestions`.
  * Test that an in-place edit changes the retrieved example label.

### M4. Job claim, lease, timeout and retry semantics are inconsistent; nothing fences a stale worker - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L135, L176-L187, L305
* **Discrepancy Description:**
  * **No reaper.** The claim selects only `state='queued'`, and nothing returns expired `running` rows to `queued`.
  * **Timeout vs extension.**
    * If the 20 s extension continues indefinitely, the lane timeout is never enforced.
    * If it stops at the timeout, a live, slow job loses its lease and runs twice.
    * The extension write can wait behind the single writer (`MaxOpenConns=1`) or busy_timeout, so "never runs twice while alive" (L179) is false.
  * **No fencing.** No lease token is checked at commit.
  * **Attempts arithmetic.** The claim always does `attempts+1`, yet 503s "don't count". Backoff after 1 h is unstated (repeat forever?).
  * **Claim SQL.** It is elided, and the TEXT time format for `run_after <= now` is unstated.
* **Rationale & Recommendation:**
  * Show the full claim SQL.
  * Reset all `running` jobs at startup (there is one server process) plus a periodic reaper.
  * Add a lease token (`lease_id` or `attempts`) in the WHERE clause of every result write.
  * Use `context.WithTimeout` equal to the lane timeout, with the extension stopping at the deadline.
  * Add a separate `transient_retries` counter with a capped backoff.
  * Test that a stale worker's commit is rejected.

### M5. Timeouts across the two processes don't add up, errors are not classified, and cost leaks - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L75, L172, L185-L188, L247; `providers/bedrock.py:34`, `providers/bedrock.py:62-94`, `providers/bedrock.py:104`; `triage/core.py:50`; `app.py:73-74`
* **Discrepancy Description:**
  * **Timeouts.** One suggest call can take about 8 minutes: up to 2 classifier calls, each with 4 Bedrock attempts at `call_timeout_s=60`, plus sleeps. The triage lane times out at 60 s, so Go retries while the brain keeps spending, and that spend never reaches `model_calls`.
  * **Errors.**
    * `ProviderPaused("login_expired")` (credentials, any `BotoCoreError`) becomes a 503 retried hourly forever, with no banner. Only the budget pause has one.
    * `ProviderPaused` carries `resume_after` as an ISO timestamp, not `retry_after` seconds.
    * `ProviderError("config")` (model not enabled) should fail fast.
    * Brain unreachable during restarts is an "other error", so the backlog fails after 3 tries, contradicting "jobs simply wait" (L247).
  * **Budget.** The check point (at claim, or per call), the month timezone, and overshoot by 3 parallel workers are unstated.
* **Rationale & Recommendation:**
  * Pass a deadline in the request (for example 50 s), and set the brain's `provider_retries` to 0-1 and `call_timeout_s` to about 20 so that Go's backoff does the retrying.
  * Return partial cost even on a 503.
  * Add an error table:

    | Error | Retries counted | Global pause | Banner |
    | --- | --- | --- | --- |
    | Throttling or usage cap | no | no | no |
    | `login_expired` | no | yes | yes |
    | `config` | yes; the job fails | no | yes |
    | Brain unreachable | no | no | no |

### M6. The fresh-judge gate is short of power at team scale; multiplicity, cross-fit leakage and the trigger loop are unaddressed - Severity: Major (zoom-out rated Blocker for milestone 4)
* **Reviewer Lens:** `egm-design`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** L147, L155-L164; `app.py:273-274`, `app.py:300-308`; `experiment/stats.py:34`; `README.md:11`, `README.md:61-63`
* **Discrepancy Description:**
  * **Power.** Each attempt judges about 80 rows, forever. Today the judge set is 60% of all rows, so it grows with the data.
    * At a true +3 points with about 7-10% discordant rows, one-sided power is about 20-30% at n=80 and about 16% at n=48.
    * 80% power needs about 690 judge rows at +3 points, or about 250 at +5 points.
  * **Waiting time.**

    | Reviewed corrections per week | Weeks per attempt |
    | --- | --- |
    | 5 | 16 |
    | 10 | 8 |
    | 20 | 4 |
    | 50 | 1.6 |

    * For a 5-10 person team (about 15-40 reviews a week) the first attempt comes in about 4-9 weeks (it needs about 134 rows; see B2).
    * The README's about 1,000 corrections to beat the LLM on priority means the first expected promotion is most of a year away, with a run of "rejected" rows in between.
    * The count rule doesn't starve the gate; low power does.
  * **Multiplicity.** "At most alpha per attempt" (L158) is true, but over K attempts the chance of a false promotion is 1 - 0.95^K (about 40% at K=10). Fresh data fixes the reuse of judge rows, not the number of tests. "Cannot silently get worse" (README:11) needs that qualification.
  * **Cross-fit leak.** Rank-row predictions come from fold models trained on all rows, including judge rows (`app.py:300-308`), so the candidate is not independent of the judge set.
  * **Small samples.** The percentile bootstrap is somewhat anti-conservative on {-1, 0, 1} differences at n of about 50.
  * **Trigger loop.** When the best candidate equals the current setting, improve returns before judging (`app.py:273-274`). If rows are not marked then, "80 unjudged" stays true and improve re-runs on every new correction.
  * **Provisional labels.** Labels are judged while still editable for 14 days.
  * **Scheduler.** None is named.
* **Rationale & Recommendation:**
  * Let the judge set grow, for example trigger when fresh >= max(80, already judged), or make the minimum configurable (for example 200).
  * Judge only corrections older than 14 days.
  * Cross-fit rank predictions using rank rows only.
  * Record no-candidate attempts without marking rows.
  * Name the scheduler (after each correction commit, or a tick in the improve lane).
  * Show the minimum detectable effect per attempt and the cumulative-attempts caveat on the Learning page.
  * Say that early gains come from retrieval, which is active from the first correction, and that the gate governs only the learner thresholds.

### M7. Section 5 review rules contradict each other and leave common cases undefined; habit bias still reaches the gate - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L142-L149, L201; `arms/hybrid.py:100-107`
* **Discrepancy Description:**
  * **Pre-fill.** L142 says the form is "pre-filled with the suggestion"; L149 says the UI shows it "without pre-selecting it as correct". A pre-filled form is pre-selected.
  * **Creation fields.** L148 says "fields set at creation are kept", but L146 says saving "sets the ticket's fields". Accept therefore overwrites a human-set area, which was itself a label.
  * **Edits during review.** Ticket-page edits while a suggestion is open are undefined, and a later Accept silently reverts them. Round-1 B1 asked that such an edit count as the correction.
  * **Needs_human.** Accept on a needs_human suggestion (no fields) cannot produce NOT NULL area and priority.
  * **Stale review.** A POST on a superseded or already-reviewed suggestion has no defined response.
  * **Per-field confirmation.** "An unchanged field counts as confirmed" records no per-field touch.
  * **Dismiss.** It merges "not a ticket" with "can't say", and dismissal is selective (hard tickets), which skews gate data toward easy ones.
  * **Habit bias.** Once the learner is trusted, habit Accepts label the learner's own output, and the cross-fit learner agrees with it. That pushes the gate toward more trust. Showing an accept rate is a dashboard, not a mechanism.
  * **Wording.** "Tickets created without a suggestion" (L148) implies suggestions are normally synchronous; every ticket starts without one.
* **Rationale & Recommendation:**
  * Pre-fill from the ticket's current values where a human set them, and show the suggestion beside them.
  * A ticket-page edit during an open suggestion becomes the correction (`kind=edited`) and closes the suggestion.
  * Disable Accept for needs_human suggestions; return 409 on a stale suggestion.
  * Add `touched_area`, `touched_priority` and `prefill_source` columns.
  * Split dismiss into two reasons.
  * Consider blind review for a random 10-20% of suggestions, with the gain reported on blind rows.

### M8. The 14-day rule is ambiguous and conflicts with the corrections key and `judged_in` - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** L110-L112, L147, L149, L155-L157, L205
* **Discrepancy Description:**
  * **Two readings.** "Keeping kind = edited, by_user and at" can mean keep the original reviewer and time, or set them to the editor and now.
    * Reading 1 credits a different user's values to the original reviewer and corrupts the per-reviewer accept rate.
    * Reading 2 moves `at`. There is no first-correction column, so the 14-day window slides with each edit.
  * **No history.** The update is in place (the primary key is `ticket_id`), and an `accepted` row turned `edited` erases the original verdict.
  * **Judged rows.** Edits to already-judged rows relabel data an attempt was decided on. Is `judged_in` kept or reset?
  * **API.** Whether API PATCH edits count is unstated (L147 says "ticket page").
  * **Dismissed tickets.** Whether manual edits after a Dismiss create a correction is unstated.
* **Rationale & Recommendation:**
  * Add `first_by`, `first_at` (the window anchor), `last_by`, `last_at` and `revision`, or a `correction_revisions` log.
  * Bump `corpus_version` on every edit.
  * Judge only after the window closes (M6).
  * State the API and Dismiss cases.

### M9. Corrections and suggestions key areas by name; rename, archive and zero areas are undefined - Severity: Major (migration 0001)
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-codebase-details`, `egm-zoom-out`
* **Affected Scope:** L90-L91, L107, L111; `app.py:194`, `app.py:298`; `arms/hybrid.py:95`; `triage/core.py:20`, `triage/core.py:31-32`
* **Discrepancy Description:**
  * `areas.name` is editable, and `corrections.area` is TEXT. A rename silently drops all earlier corrections from the learner, retriever and gate (`app.py:194`).
  * Whether archived areas are excluded is unstated.
  * With zero areas, the schema enum becomes `["none"]` and every answer becomes needs_human.
* **Rationale & Recommendation:**
  * Store `area_id`, or make names immutable and only archive.
  * State the archived-area rule.
  * Define triage with no areas (skip, with an admin prompt).

### M10. Milestone 1 is about 2x its estimate, and the 25-block total is not credible - Severity: Major
* **Reviewer Lens:** `egm-zoom-out` (Major); `egm-design`, `egm-implementation-readiness` (Nit)
* **Affected Scope:** L246, L248-L249, L317-L328
* **Discrepancy Description:**
  * **Milestone 1 (6 blocks)** contains:
    * the Go module, modernc and a migration runner;
    * the full 17-table DDL;
    * two pools;
    * `serve` and `setup-link`;
    * `/healthz`, the Host check and CSP;
    * the template layout with embedded htmx;
    * both Dockerfiles, the brain's before the brain exists;
    * compose with a shared volume;
    * Go plus Python 3.10/3.12 CI (which needs the `requires-python` change);
    * the setup token;
    * argon2id, the 10k password list, sessions, CSRF and the rate limit with proxy parsing;
    * about 7 auth test groups.

    That is realistically 10-12 blocks.
  * **Other milestones, as estimated by zoom-out:**

    | Milestone | Plan (blocks) | Estimate (blocks) |
    | --- | --- | --- |
    | 2 | 4 | 6-8 |
    | 3 | 6 | 8-10 |
    | 4 | 5 | 9-12 |
    | 5 | 4 | 6-8 |

    The total is about 40-50 blocks.
  * **Unassigned work:** the pre-migration backup with retention, the `backup` command and the Caddy profile are in no milestone.
  * **Release candidate.** The first release candidate comes after milestone 4, but invites are in milestone 5, so a team cannot add a teammate.
* **Rationale & Recommendation:**
  * Split milestone 1:
    * 1a (3-4 blocks): serve, store, a migration with only `users`, `one_time_tokens` and `sessions`, `/healthz`, the server Dockerfile, a server-only compose file, Go CI;
    * 1b (4-5 blocks): setup, login, logout, argon2, sessions, CSRF.
  * Add tables per milestone with later migrations.
  * Move invites before the release candidate.
  * Re-estimate per milestone.

### M11. Environment and configuration are incomplete for milestone 1 - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`, `egm-comprehension`, `egm-zoom-out`
* **Affected Scope:** L68, L187, L214, L217, L225, L228, L235-L236, L241, L244; `app.py:70-71`, `app.py:144-153`; `providers/bedrock.py:35-36`
* **Discrepancy Description:**
  * **No env table.** Missing: the listen address and port (8080 is only implied), the database path, the brain URL, the log level, and the model id and region.
  * **`RSI_SECRET_KEY`** is generated but has no use: sessions are random hashed ids and CSRF is per session. This is round-1 M7 again.
  * **Startup validation.** Behaviour when `RSI_BASE_URL` is unset or malformed is not given, nor whether the port must match for the Host check.
  * **Proxies.** The `RSI_TRUSTED_PROXIES` default, and which `X-Forwarded-For` entry is used, are not given.
  * **".env: fill in 4 values"** never names the values.
  * **Env overrides (L68) are not wired.** `load_settings` reads only `config.yaml` and rejects unknown keys. `BedrockProvider` passes `region_name` from `cfg.aws_regions` (default us-east-1), so `AWS_REGION` is ignored. The bearer-token option needs a region too.
* **Rationale & Recommendation:**
  * Add one table: name, required, default, used by, startup validation.
  * Drop `RSI_SECRET_KEY` or give it a concrete use.
  * Give the env-to-config map (`RSI_MODEL`, `AWS_REGION` -> `aws_regions`, `RSI_GATE_*`).

### M12. SQLite connection settings are wrong or missing; the DDL omits FTS5 and rate-limit state - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`, `egm-design`, `egm-comprehension`
* **Affected Scope:** L53, L78-L128, L178, L183, L191, L217, L221, L248-L249, L274
* **Discrepancy Description:**
  * **Read pool.** `_txlock=immediate` on the read pool makes every read take the write lock, which serializes readers behind the writer.
  * **DSN syntax.** modernc uses `_pragma=busy_timeout(5000)`. `foreign_keys(1)` is never set, so every REFERENCES is unenforced. `journal_mode(WAL)` and `synchronous(NORMAL)` are not given.
  * **Migrations.** No bootstrap (no `meta` table means version 0), one transaction per file, `go:embed` location, no backup on a fresh database, and no startup check for the SQLite version or FTS5.
  * **DDL gaps:**
    * no FTS5 virtual table or triggers, although search is mandated at L191;
    * no rate-limit storage;
    * no comment "metadata" column for the context `dedupe_key` (L183);
    * adding `'connector'` to a CHECK (L274) means a table rebuild.
  * **Second writers.** `docker compose exec ... setup-link | backup | migrate` are second writer processes, contradicting "one writer process" (L53).
* **Rationale & Recommendation:**
  * Give exact DSNs for the writer, the reader and the brain.
  * Give the migrate algorithm and the startup checks.
  * Add the `tickets_fts` DDL and triggers in the milestone that needs them.
  * State that rate-limit state is in memory in a single process.
  * Correct the one-writer claim (busy_timeout covers the `exec` commands).

### M13. Auth design gaps - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L195-L196, L211-L228
* **Discrepancy Description:**
  * **Rate limit.** Lockout per (account, IP) pair lets an attacker spray one account from many IPs without limit. Storage and restart behaviour are not given.
  * **Pre-session CSRF.** Login, setup and invite forms have none (login CSRF).
  * **Sessions.** Missing:
    * a new session id at login (session fixation);
    * revoking sessions and API tokens on deactivation, password change, reset or role change;
    * last-admin protection;
    * the reset route (only `/invite` is routed).
  * **CSP vs htmx.** CSP has no `style-src`, so `default-src 'self'` blocks htmx 2's injected indicator styles. `includeIndicatorStyles=false`, `allowEval=false`, banning `hx-on`, and how the CSRF token reaches htmx (`<meta>` plus `hx-headers`) are unstated (round-1 M8).
  * **argon2id.** m=64 MiB per attempt, with only failure-based limits, is a memory-DoS surface.
  * **Unstated details:** whether hashes use the PHC string format with rehash on parameter change; the source and path of the common-password list; whether earlier setup tokens are invalidated on restart.
  * **Logging.** Logging the setup link (L219) contradicts "nothing secret is logged" (L228).
* **Rationale & Recommendation:**
  * Add a per-account progressive delay or global cap.
  * Check Origin against `RSI_BASE_URL` on pre-session POSTs.
  * Rotate the session at login, and revoke on the listed events.
  * Protect the last admin.
  * Bound concurrent hashing.
  * State the htmx config.
  * Acknowledge the setup-link log as the one exception.

### M14. The install path is not smooth as written - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L57-L58, L232-L250, L285
* **Discrepancy Description:**
  * **Piped script.** `curl ... | sh` that "asks for RSI_BASE_URL and the model credentials" cannot read answers: stdin is the script, so `read` consumes script lines unless it reads `/dev/tty`. "Read it first" contradicts piping it.
  * **Pins.** Files are fetched from `main`, and image tags are unpinned (round-1 M9).
  * **Images.** Base images are not named. In a distroless or static Go image there is no shell or curl for the healthcheck, and no `healthcheck` subcommand exists (L280).
  * **Compose details missing:**
    * the brain healthcheck command;
    * the published port;
    * the restart policy;
    * `depends_on: condition: service_healthy`;
    * the uvicorn worker count, which must be 1 for the caches to make sense;
    * the volume UID (M1);
    * the UID that reads a mounted `~/.aws`;
    * how `RSI_DOMAIN` relates to `RSI_BASE_URL`;
    * a restore procedure.
  * **Wording.** "Waits for the brain before enqueueing triage (jobs simply wait)" is self-contradictory.
* **Rationale & Recommendation:**
  * Make the manual path primary, and make `install.sh` non-interactive (it generates the secrets and the user edits `.env`) or read from `/dev/tty`.
  * Pin release tags.
  * Add a `rsi-server healthcheck` subcommand.
  * Give the full compose file and a restore procedure.

### M15. No exact file allowlist, no versions, no CI contents, and tests are topics - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness` (Blocker); `egm-codebase-details`, `egm-zoom-out`, `egm-design`, `egm-comprehension` (Major or Nit)
* **Affected Scope:** L276-L315, L321-L322; `CLAUDE.md` ("plan file lists are an exact allowlist")
* **Discrepancy Description:**
  * **Files.** Section 12 gives directory globs and no create or modify markers. Files to mark as modified include `app.py`, `cli.py`, `triage/core.py`, `pyproject.toml`, `uv.lock` and `README.md`.
  * **Versions.** Go 1.23 has been out of support since August 2025, and current `x/crypto` and modernc releases need newer `go` directives. Go modules are "pinned in go.mod" with no versions.
  * **CI.** `ci.yml` has no stated Go version, vet, race detector, uv version, matrix, extras, ruff or mypy steps. How the Go contract test starts the brain is not stated. Whether "one admin logs in inside Docker" is a CI check or manual is not stated.
  * **Tests.** They are grouped by language, not by milestone exit. They have no setup or assertion (for example "kill after claim; restart; suggestions count = 1").
* **Rationale & Recommendation:**
  * Add a per-milestone table of exact repository paths, marked new or modified.
  * Choose a supported Go version (1.25 or 1.26) and list exact module versions.
  * Give CI job steps.
  * Add a test table per milestone with name, setup and assertion.

### M16. Suggestion columns, cost and settings are not produced by today's code - Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`
* **Affected Scope:** L107-L108, L113, L123, L130; `app.py:75`, `app.py:220-228`; `arms/hybrid.py:23-24`; `triage/core.py:56-63`; `interfaces.py:111-120`
* **Discrepancy Description:**
  * **`from_learner`** is a single concatenated TEXT ("area", "priority", "areapriority", "-") with no documented encoding.
  * **`p_area` and `p_priority`** are not produced today (`app.triage` discards the Prediction).
  * **Cost.** `ModelResponse.cost_usd` and token counts are dropped inside `LLMClassifier`, so up to 2 calls per suggestion are invisible.
  * **`trust_settings`** has no seed row (the code default is `NEVER = 1.01`).
  * **The price table source** (`DEFAULTS.price_per_m_tokens`) and the `model_calls.caller` values are not given.
  * **Read list.** The allowed read list (L130) omits `suggestions.id` and `ticket_id`, which the join needs.
* **Rationale & Recommendation:**
  * Define the encodings; `p_*` is the learner's top-class probability.
  * Add a usage accumulator or new Classification fields as a modify item.
  * Seed `trust_settings` with (1.01, 1.01).
  * Complete the read list.

### M17. The brain's concurrency model is unspecified, so head-of-line blocking moves into the brain - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** L43-L46, L170-L174; `app.py:255-308`
* **Discrepancy Description:** Go has lanes, but one brain process serves both endpoints. Improve is CPU-bound and holds the GIL: 5 folds, a 144-cell grid and 2,000 resamples. How suggest is served meanwhile is undefined: worker count, sync or async endpoints, or a process pool. Caches are also duplicated per worker.
* **Rationale & Recommendation:** Run improve in a `ProcessPoolExecutor` or a separate worker, state the suggest thread count, and keep one uvicorn worker.

### M18. Scope: speculative v1 items, no cold-start path, thin alternatives, and no Risks section - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-design`
* **Affected Scope:** L35-L37, L65, L69, L88-L89, L98-L104, L137, L187, L191, L200, L205, L235, L342; `cli.py:24-39`; `README.md:63`
* **Discrepancy Description:**
  * **Cold start.** There are 0 corrections at install. Round-1 M2's historical import was dropped silently in the section 15 row.
  * **Speculative items:**
    * the viewer role (no user needs it, and it adds a role check to every route);
    * API tokens and `/api/v1` (no consumer in v1);
    * 4 link kinds;
    * FTS5 (LIKE is enough at team scale);
    * an events table that no page reads;
    * a budget pause at about $0.0001 per triage;
    * `RSI_SECRET_KEY`.
  * **Alternatives.** L37 records a decision, not a trade-off. Not weighed: a shared file vs Go sending rows (a stateless brain), the brain as a Go subprocess speaking JSON lines (one image), and SQLite vs Postgres for two processes.
  * **No Risks section.** It should cover:
    * a single host and the filesystem limits;
    * the brain as a single point of failure for triage;
    * cold start;
    * gate power.
* **Rationale & Recommendation:**
  * Add an admin or CLI import of historical tickets: run them through suggest for real `llm_*`, and store them as corrections of kind `imported`. That is about 2 blocks.
  * Cut or defer the speculative items, or justify each.
  * Add the alternatives and a Risks section. (These are scope choices for the user, not defects.)

### M19. No glossary, stale cross-references, and section 15 overstates again - Severity: Major
* **Reviewer Lens:** `egm-comprehension` (Blocker for the "what the gate changes" part); all others (Major or Nit)
* **Affected Scope:** L3, L14, L65, L73, L113, L133, L151, L159, L317, L330-L354
* **Discrepancy Description:**
  * **What the gate changes.** The doc never says that the learner replaces the LLM's field only when its probability exceeds tau, or that tau is all the gate changes. A reader must find this in README:19-27.
  * **Undefined terms:**
    * gate, learner, rank and judge sets, cross-fitted;
    * tau, `joint_oks`, `from_learner`, `settings_json`;
    * the `improve_attempts.status` values, `meta.triage_mode`, "hybrid answer", "fake provider";
    * MCP (never expanded);
    * 25-minute blocks, elephant and goldfish.
  * **Cross-references.** "Draft 1's B1 / M3" refers to review ids, not to Draft 1, which the reader cannot see.
  * **Assignee.** L14 still says the agent proposes an assignee (round-1 M15).
  * **Roles.** There is no role x action matrix: who may review, improve or edit, whether reporters review their own tickets, and what viewers can see.
  * **Section 15 overstates.** It marks most items fixed that are only partly fixed (see the table above). The earlier UI review's open majors are still untracked.
* **Rationale & Recommendation:**
  * Add a three-sentence "how a suggestion is made" paragraph and a glossary.
  * Write "review finding B1 (`goldfish_review_product.md`)" instead of "Draft 1's B1".
  * Fix L14.
  * Add a roles matrix.
  * Mark each section 15 row fixed, partly or deferred.

---

## Nits (grouped)

**Schema and state**
* `tickets.version`: which edits bump it (title and body only?) decides supersede and re-triage (L96, L134).
* `improve_attempts` should store the judge ids (or their hash) and a prompt hash so an attempt can be reproduced. Prompt edits mix `llm_*` answers from different prompts in the gate rows (L114-L117).
* Gate-row order becomes lexicographic with `"t" + id` ("t10" < "t2"), and it sets the cross-fit folds (`app.py:294`, `app.py:303`). State the ORDER BY.
* The brain should read `trust_settings` on every request (outside the corpus cache) so that a promotion takes effect at once (L164).
* `events.old` and `events.new` formats; "after attempts" should read "after 3 counted attempts" (L135).
* The `connector` lane is not in the jobs CHECK (L274). Note that a migration adds it.

**Wording**
* L37: "about 25% less" of what (effort)?
* L162: the button has the same condition as the automatic trigger, so its purpose is unclear (only a retry?).
* L158: also state the cumulative false-promotion risk on the Learning page (M6).
* The bootstrap seed (`cfg.seed`) is not stated.

**Packaging and ops**
* The `uv.lock` re-lock for Python 3.12 touches the whole research lock. Confirm that the research results reproduce on 3.10.
* arm64 builds and the Caddy profile could be docs-only in v1.
* Section 16 lists two tuning questions. The decisions actually left open are B2, M7, M8, M9, M2, the roles, cold start and automatic improve on or off. List them.

---

## Answers to the specific questions

* **Is the Go/Python split sound?** Mostly yes in principle (one writer, brain read-only). As written it is not:
  * cross-container WAL needs the same UID and a writable `-shm` (M1);
  * `schema_version` mixes the database and contract versions (M2);
  * `corpus_version` doesn't reach the id-keyed caches and races (M3);
  * the contract itself is missing (B1).

  A stateless brain (Go sends the rows) is a simpler alternative worth weighing.
* **Is the fresh-judge rule statistically sound? Does it starve the gate?** The idea is sound, but the rule as written contradicts itself (B2). Per-attempt alpha holds only up to a cross-fit leak, and multiplicity across attempts is unaddressed. At small volumes the count rule delays attempts by weeks, and power (about 20-30% at n=80) means most attempts are rejected (M6).
* **Is the review learning data clean? Is the 14-day rule coherent?** It is cleaner than Draft 1. Still open: creation fields overwritten by Accept, undefined edits during an open suggestion, habit bias (M7). The 14-day rule is not coherent: attribution, window anchor, `judged_in` and API edits are all unresolved (M8).
* **Are the job lease and idempotency rules correct?** No:
  * the UNIQUE `dedupe_key` breaks single-flight (B3);
  * there is no reaper or fencing, and the attempts arithmetic contradicts uncounted retries (M4);
  * the timeouts and error classes don't match the provider code (M5).
* **Is the auth design secure?** The core is sound. The gaps are login CSRF, account spraying across IPs, session rotation and revocation, last-admin, CSP vs htmx, and argon2 memory DoS (M13).
* **Is the install smooth?** Not yet: interactive prompts on a piped script, unpinned fetches and tags, the distroless healthcheck, and the volume UID (M14).
* **Is milestone 1 small and buildable?** No: it is about 10-12 blocks (M10), and it needs decisions on the DDL (B3, M9, M8 columns), the env table (M11), DSNs (M12) and files (M15).

## Overall verdict: NOT READY

All five reviewers returned NOT READY. Draft 2 resolves the round-1 direction questions: scope, suggest-only, the Go writer, and MCP safety. Only 3 of 21 round-1 findings are fully fixed, and 18 are partly fixed.

**Before milestone 1** (they change migration 0001 and the compose file):
* B3 (the partial unique index);
* M9 (area ids);
* M8 and M7 (correction columns);
* M1 (UID and mount);
* M11 and M12 (env table and DSNs);
* split milestone 1 (M10).

**Before milestone 2:**
* B1 (the contract);
* B4 (the boto3 / uv plan);
* B5 (ticket prompt, validator, `errored`);
* M3 (cache invalidation);
* M5 (deadlines and the error table);
* M17 (brain concurrency).

**Before milestone 4:** B2 and M6 (rewrite the gate rule as an algorithm and address power and multiplicity).
