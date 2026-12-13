# Goldfish Review Report (UI design, Draft 1)

**Target:** `/home/shrinet82/projects/RSI/docs/process/ui_design.md` (Draft 1, lines 1-141).
**Context (read-only):** `README.md`, `src/rsi/app.py`, `src/rsi/cli.py`, `src/rsi/arms/hybrid.py`, `src/rsi/triage/prompt.py`. Reviewers also read `src/rsi/triage/core.py`, `src/rsi/arms/few_shot.py`, `src/rsi/interfaces.py`, `src/rsi/providers/bedrock.py`, `src/rsi/ownership/team.py`, `pyproject.toml`, `tests/stage1/test_architecture.py`, `CLAUDE.md` and `docs/process/implementation_plan.md`.
Line references: `L` = ui_design.md; `app.py:N` = `src/rsi/app.py`. The synthesizer checked the load-bearing code claims against app.py: `ticket_id_for` hashes the text (app.py:120-121); `open_db` calls `sqlite3.connect` with the default `check_same_thread` and no lock (app.py:137-141); `corrections` has `ticket_id PRIMARY KEY`, `area`/`priority NOT NULL` (app.py:102-104); `correct()` uses a positional `INSERT OR REPLACE ... VALUES (?, ?, ?, ?)` (app.py:251); `triage` returns already-stored ids unchanged and writes rows only after classification (app.py:211-236).

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |
| `egm-implementation-readiness` | completed |
| `egm-codebase-details` | completed |

## Summary

* Blockers: 6. Majors: 19. Nits: about 14 (grouped).
* **Overall verdict: NOT READY.** The design describes the UX well. It does not yet describe the backend it needs. Several of its claims about the existing code are wrong: the connection has a lock, `rsi.app` keeps its current API, additive `ADD COLUMN` is enough, and the gate scores only tickets.
* Answers to the questions put to the panel:
  * **Is chat-first the right primary surface?** No, by unanimous view. The main user is the triager (L21), and the fast path lives in the Queue (L49). Make a review queue the default view and keep chat as intake (M1).
  * **Is the correct/confirm loop effortless?** Close, but not yet. Correcting takes three steps. Keyboard semantics are ambiguous. There is no undo. Confirm has no defined meaning on chatter or needs-human cards. A confirmation can't be told apart from a correction (M2, M3).
  * **Is v1 scope right?** Too much: about 2-3x the 6-8 block estimate. Settings, Import, the cost counter, the "Why" panel, SSE, themes and 360 px are the candidates to cut. Missing essentials: message identity, a pending/failed message state, undo, error states and first-run states (M8; B1, B3).
  * **Are the API and data model consistent with app.py?** No (B1, B2, B6, M4, M5, M14).
  * **Are the security defaults sound?** No. Localhost without a token is open to CSRF and DNS rebinding, and the XSS rule is too narrow (B4, M16).
  * **Is anything ambiguous enough to block building?** Yes: the audience (open question 1), message identity, the threading model and the message lifecycle (B1, B2, B3, B5).
* Points of agreement worth keeping: the server calls `Workspace` methods. The LLM/learned badge, learner share, attempt history, active settings and prompt validation are all backed by existing code (`from_learner`, `status()`, `promotions`, `active_settings()`, `validate_template`/`editable_region`). Confirm-as-correction matches how the gate counts today (README, `correct()` docstring).

---

## Blockers

### B1. Chat messages are keyed by a hash of their text, so repeated messages merge - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-zoom-out`, `egm-comprehension`, `egm-implementation-readiness`, `egm-codebase-details` (all five)
* **Affected Scope:** L33, L81, L89-L93, L103; app.py:120-121, app.py:211-217, app.py:234, app.py:103
* **Discrepancy Description:** `ticket_id_for` is `"t" + sha256(text)[:12]`. `triage` returns any stored id unchanged and inserts with `INSERT OR IGNORE`. In a chat, two posts of "thanks!" or two reports of "deploy is down" a week apart become one ticket. That ticket has one author, one timestamp and one card, and it is never re-classified. Corrections are keyed by `ticket_id`, so correcting one post corrects every repeat. The new `tickets.author` column (L81) can't hold the right value for duplicates. The API also mixes identifiers: POST returns "the message id" (L89), but the actions use `/api/tickets/{id}` (L91-L93).
* **Rationale & Recommendation:** Mint a unique id per post, either a uuid or a `messages` table with an autoincrement key. Pass it as the explicit `tid` to `Workspace.triage([(id, text)])`, which already accepts explicit ids. Keep hashing only for CLI calls that supply no id. State whether message id equals ticket id and use one name for it in the API. Use the autoincrement id as the pagination cursor (`created_at` has one-second resolution).

### B2. The threading model contradicts the code: one SQLite connection can't be shared across threads - Severity: Blocker
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`, `egm-design`, `egm-zoom-out`
* **Affected Scope:** L76, L79-L80, L116; app.py:137-141, app.py:167-173, app.py:212
* **Discrepancy Description:** L80 says "the connection uses a lock". There is no lock anywhere in app.py. `open_db` uses the default `check_same_thread=True`, so FastAPI's threadpool plus a worker thread will raise `ProgrammingError`. A mutex alone does not fix that. app.py:212 ("sqlite stays on this thread") assumes a single thread. With a shared connection, one thread's `commit()` would also commit another thread's half-finished writes (from `triage`, `correct`, or `improve`'s `_record`). "SQLite on one writer thread" could mean either of two different designs. Running the CLI against the same `rsi.db` at the same time as the server is not discussed.
* **Rationale & Recommendation:** Choose one design and write it down. Option (a): `check_same_thread=False` plus one `RLock` held by a named server-side wrapper around every `Workspace` call. Option (b): one connection per thread with WAL mode and `busy_timeout`. Option (c): a single DB-owner thread with a queue. List this as a change to `rsi.app` (see B6). Keep `improve`'s computation outside any lock.

### B3. Message lifecycle: there is no pending state, no restart behaviour and no failure handling - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design`, `egm-codebase-details`
* **Affected Scope:** L37, L79, L89; app.py:99-100, app.py:230-236; triage/core.py:55-58; interfaces.py:28; providers/bedrock.py:82-104
* **Discrepancy Description:** "Store and queue for triage" (L89) has nowhere to store the message. `triage` writes a row only after classification. `needs_human`, `from_learner` and `settings` are NOT NULL, so a pending row can't be inserted. A pending row stored under the same id would also be returned "as stored" and never classified. A restart loses the in-memory queue. `ProviderPaused` (throttling, quota, expired credentials) is not a subclass of `ProviderError`, so it escapes `classify`, aborts the whole `ex.map` batch and commits nothing. The card then shows "thinking…" forever. "Needs a human" (L37) covers only an invalid answer from the model.
* **Rationale & Recommendation:** Persist messages with a status of `pending|triaged|failed`, and re-queue pending messages in id order on startup. Run one daemon worker that catches every exception, marks the message failed and emits an event. On `ProviderPaused`, keep the message pending, back off and show a "provider paused, check credentials" banner. Give the card a failed state with a Retry action, and set a timeout on "thinking…". Define the shutdown drain.

### B4. The localhost-without-token default is open to CSRF and DNS rebinding, and the token flow is undefined - Severity: Blocker
* **Reviewer Lens:** `egm-design` (Blocker), `egm-implementation-readiness` (Major)
* **Affected Scope:** L7, L24, L89-L99, L120-L121, L128
* **Discrepancy Description:** Binding to 127.0.0.1 does not protect the server from the user's own browser. Any page the user visits can send simple cross-origin POSTs with no preflight: form or multipart to `/api/import`, an empty body to `/api/improve`, and possibly text/plain to `/api/messages`. That costs Bedrock spend and leaves permanent gate records. Through DNS rebinding, an attacker can read `/api/messages` and `/api/events` and can PUT `/api/prompt` and `/api/config`, including `aws_profile`. The token itself is also undefined: who supplies or generates it, the header name, the one-time URL, the cookie flags, and how `EventSource` authenticates (it can't send headers).
* **Rationale & Recommendation:** Always require a per-launch random token, Jupyter-style: print `http://127.0.0.1:8765/?t=<token>`, set an `HttpOnly; SameSite=Strict` cookie and redirect. Also accept `Authorization: Bearer` for future connectors. Compare the token in constant time. Enforce a Host allowlist (TrustedHostMiddleware). Check Origin and `Sec-Fetch-Site` on writes. Accept only `application/json` on JSON endpoints, and send no CORS headers. Require the token for any non-loopback `--host`. State that plain HTTP on a LAN exposes the token.

### B5. The audience (open question 1) is undecided, yet the default view, auth and scope depend on it; the open questions are not the blocking ones - Severity: Blocker
* **Reviewer Lens:** `egm-design` (Blocker), `egm-zoom-out` (Major), `egm-comprehension` (Major)
* **Affected Scope:** L7, L20-L24, L32, L78, L81, L120, L126-L130
* **Discrepancy Description:** L7 promises "a team posts messages in a chat", but the default binding is one machine, and connectors are out of scope (L12). The two answers lead to different builds:
  * **Single user:** the name menu, roles, the `author`/`by` columns, multi-tab sync and the token mostly lose their purpose.
  * **Small team on a LAN:** the token, real attribution, role enforcement and concurrent-edit rules become mandatory.

  Q2 (channels) is already decided at L32. Q1 is answered in practice by section 7. The questions that actually block the build are missing: message identity (B1), confirm semantics (M3), the permission matrix (M13) and settings reload (M7).
* **Rationale & Recommendation:** The user should answer Q1 before Draft 2. The panel's default is single user on localhost. Under that default, drop the name menu, roles, author attribution and multi-tab sync from v1 (but keep the always-on token from B4). Rewrite section 8 so it lists the decisions that block building, and mark Q2 and Q3 as non-blocking, each with a default.

### B6. "`rsi.app` keeps its current API; the server is a thin layer" is false, and the migration is a single sentence - Severity: Blocker
* **Reviewer Lens:** `egm-codebase-details` (Blocker), `egm-implementation-readiness`, `egm-design`
* **Affected Scope:** L81-L83, L103, L116; app.py:96-109, app.py:137-141, app.py:251
* **Discrepancy Description:**
  * The design needs these changes inside app.py:
    * new columns and a migration;
    * thread safety (B2);
    * unique ids (B1);
    * storing example ids (M5);
    * a not-a-ticket path (M4);
    * a confirm/correct distinction (M3);
    * recomputing the owner on read (M14);
    * reloading after a settings change (M7);
    * cost persistence (M10);
    * a full attempt history (`status()` returns `LIMIT 5`);
    * `ProviderPaused` handling (B3);
    * progress reporting for import (M9).
  * No migration mechanism exists. `SCHEMA` is `CREATE TABLE IF NOT EXISTS`, and there is no `user_version`. A bare `ADD COLUMN` fails with "duplicate column" on the second open.
  * `ADD COLUMN` can't drop the NOT NULL on `corrections.area` and `corrections.priority`.
  * `correct()` inserts positionally, so adding columns breaks it.
  * `by` is an SQL keyword.
* **Rationale & Recommendation:** Replace L116 with an explicit list of `rsi.app` changes, each with its test. Specify migrations gated by `PRAGMA user_version`, with the exact ALTER statements, DEFAULT values for existing rows, and whether the CLI also migrates. Rename `by` to `corrected_by`, and rewrite inserts with explicit column names. Add a test that opens a v0 `rsi.db` made by the current CLI.

---

## Majors

### M1. Chat-first is the wrong default for the main user, and the design weighs no alternatives - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-zoom-out` (both explicitly); `egm-comprehension` (implicitly)
* **Affected Scope:** L7, L9, L21, L28-L50
* **Discrepancy Description:** The triager is "the main user" (L21), and confirm/correct is "the one loop" (L9). Yet the default view is a feed that mixes chatter and tickets and offers mouse actions per card, while the fast keyboard path lives in the secondary Queue (L49). With no connector, real conversation won't move into a localhost page, so the chat becomes an intake box and a demo. The gate needs many confirmations (README), and those come from deliberate review passes over a queue. There is no alternatives section comparing queue-first, chat-first, a hybrid inbox, `http.server` vs FastAPI, polling vs SSE, or a TUI.
* **Rationale & Recommendation:** Make a review inbox the default view: unreviewed first, keyboard driven, with an unreviewed-count badge on the rail. Put a "Triage a message" box at its top, or keep Chat as a secondary intake view. Reuse the card from L33-L43 as the row-detail panel. Add a short alternatives section.

### M2. The confirm/correct loop is not yet effortless - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-zoom-out`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** L38-L43, L49, L108
* **Discrepancy Description:**
  * Correcting takes three steps: open the menus, pick, then Save (L40).
  * The keys conflict. After pressing `2`, does Enter confirm the bot's answer or the edit? Does a number key save immediately?
  * "1 to 3" and "P1/P2/P3" assume fixed priorities, but `team.yaml` priorities are configurable.
  * There is no undo, although one-key actions write gate data.
  * The Queue has no not-a-ticket key, and chatter can't be reviewed there (the Queue lists "tickets").
  * The owner is shown but can't be corrected, because it is derived from the area.
  * Single-letter shortcuts fire while typing in the composer.
* **Rationale & Recommendation:** Make each field change save immediately as one correction, with a toast and a few seconds of undo. Publish the full key map (`n` not-a-ticket, `u` undo, Esc), with number keys mapped to the team's priority order. Activate the keys only when focus is in the list, not in an input. Add a "bot said not a ticket" filter to the Queue. Show "owner follows area" on the card.

### M3. Confirm can't be told apart from correct, history is overwritten, and one-key confirm feeds bias into the learner and the gate - Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-design`, `egm-comprehension`, `egm-zoom-out`
* **Affected Scope:** L39, L42, L47, L56-L57, L82, L91; app.py:103, app.py:223-226, app.py:251, app.py:292-298
* **Discrepancy Description:** L82 is accurate that the gate counts a confirmation. But "a new `confirmations` path" is not a table, a flag or new code; it is `correct()` called with the shown values. Several things follow:
  * The status confirmed vs corrected (L47) can only be derived by comparing the correction with the ticket.
  * `INSERT OR REPLACE` keeps only the last action, so "who confirmed it and when" (L42) is lost on any later edit.
  * The "bot's answer" may be the learner's own override. Rubber-stamped confirmations then train the learner on its own output and tilt the gate toward the settings that produced them.
  * Enter-to-confirm makes rubber-stamping the easy path, and it fills the "corrections" counter.
  * Confirm on chatter or needs-human cards would raise: their area and priority are None, and `correct()` rejects that.
* **Rationale & Recommendation:** Store a `kind` (confirm or correct) with reviewer and time, or keep an append-only review log next to the latest-answer table. Show the LLM's answer beside the learner's when they differ (`llm_area`/`llm_priority` are already stored). Report agreement separately for confirmations. Decide whether confirmations weigh the same as corrections. Define what confirm does for each card state (see M4).

### M4. "Not a ticket", chatter overturn and needs-human have no state table, and the gap statement is inaccurate - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** L37, L41, L43, L93, L103; app.py:99, app.py:103, app.py:188-194, app.py:247-250, app.py:292-298; hybrid.py:104-106; prompt.py:57-58
* **Discrepancy Description:**
  * L103 does not say what goes into the NOT NULL `area` and `priority` for an `is_ticket = 0` correction.
  * "The gate scores only tickets" is imprecise. `_gate_rows` does not filter on `is_ticket`. Rows where the LLM predicted chatter or needs-human score 0 for both arms, but they stay in the denominator and count toward the 60 minimum.
  * `tickets.is_ticket` already exists and holds the LLM prediction, so the new column needs a distinct name.
  * It is not stated whether not-a-ticket rows become retrieval examples. The example format (`-> area, prio`) can't express chatter.
  * "Overturn" (L43) and "asks a person to pick" (L37) have no defined action.
  * Mixed actions (not-a-ticket, then correct) silently overwrite each other.
* **Rationale & Recommendation:** Add a small state table with rows for what the bot said (ticket / chatter / needs-human / pending / failed), columns for the action (confirm / correct / not-a-ticket / undo), and in each cell the stored row, the next card state and the allowed actions. Name the column `truth_is_ticket`. Choose between a table rebuild and an intentional sentinel area (a sentinel is filtered by `corrections()` and `_gate_rows()` automatically, but needs a new path past `correct()`'s area check). Name the two queries that change. Alternatively, per zoom-out, defer "Not a ticket" from v1, since a chatter overturn already works through `correct()`.

### M5. The "Why" panel needs data that triage does not store, and k is 8, not 3 - Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-design`, `egm-zoom-out`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** L36, L54; app.py:76, app.py:206, app.py:224-228; triage/core.py:43, triage/core.py:62; few_shot.py:23-44
* **Discrepancy Description:** `LLMClassifier` returns `example_ids`, but `Workspace.triage` drops them. `examples_k` defaults to 8. Recomputing the examples later shows different neighbours, because corrections change and are overwritten, which undercuts the "honest" claim (L54). The examples explain the LLM's answer, not a learner-decided field. "Link to its message" fails for corrections from the CLI or an import, and under B1.
* **Rationale & Recommendation:** Either store `tickets.example_ids` (a JSON list) at triage time and label the panel "examples shown to the LLM (top 3 of k)", with a fallback for none, or cut "Why" from v1. Do not approximate it.

### M6. "Try to improve now" has no concurrency control, invites repeated testing, and its progress bar means nothing past 60 - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-codebase-details`
* **Affected Scope:** L56, L60-L61, L97, L130; app.py:255-281, app.py:267, app.py:312-316
* **Discrepancy Description:**
  * `improve()` is CPU-bound: 5-fold cross-fitting, a 12x12 grid and 2,000 bootstrap resamples. Running it on a request thread or under the DB lock stalls triage.
  * A double click or two tabs record two attempts.
  * The seed is `cfg.seed + len(rows)`, so re-running with no new corrections repeats the result and adds a duplicate history row.
  * Each press is another test at alpha 0.05. Pressing until it passes undermines the README's "cannot silently get worse".
  * "142 corrections; the gate needs 60" is a bar that is already full.
  * The "84 corrections the learner had never seen" in L60 is the judge-split size, which `improve()` neither returns nor stores. "Never seen" also misdescribes cross-fitting.
* **Rationale & Recommendation:** Use a single-flight lock: either return 202 and deliver the result as an event, or return 409 while a run is in progress. Show "N new corrections since the last attempt" and enable the button only when N reaches a floor. The same rule can answer Q3 later. Add the judge size to `improve()` output and to `promotions`, and word the sentence from stored fields.

### M7. Settings editing threatens the product's main promise and has no reload story; defer it - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-design`, `egm-implementation-readiness`, `egm-codebase-details`, `egm-comprehension`
* **Affected Scope:** L16, L22, L63-L67, L98, L123; app.py:160-163, app.py:176-184, app.py:194, app.py:298; tests/stage1/test_architecture.py:52-54; ownership/team.py:48-54
* **Discrepancy Description:**
  * Editing the prompt from the UI is an ungated change to model behaviour. That contradicts "it cannot silently get worse". No per-ticket prompt hash is stored.
  * `Workspace` loads `team`, `prompt` and `cfg` once, so a PUT has no effect without a reload.
  * Removing or renaming an area silently drops its corrections from the learner, retrieval and the gate.
  * The dry-run switch in a live workspace writes fake "P3, first area" rows into the same tables.
  * `aws_profile` becomes editable over HTTP.
  * There is no team validator (`parse_team` only does dict access).
  * `yaml.safe_dump` drops the template comments.
  * The architecture test and plan rule say only `ownership/admin.py` writes `team.yaml`.
  * L22 says the lead "approves", but section 3.4 describes direct editing.
* **Rationale & Recommendation:** Cut Settings editing from v1. Show a read-only panel (team, the editable prompt region via `editable_region`, provider and model) with "edit `rsi-workspace/*.yaml` and restart" or a Reload button. If it stays, specify:
  * reload under the lock, between worker items;
  * an "N corrections will be excluded" warning on area changes;
  * blocking the dry-run switch on a non-empty workspace;
  * routing writes through `admin.py`, using a temp file plus `os.replace`;
  * an ETag/409 check for concurrent edits;
  * the list of editable config keys.

### M8. v1 scope is too large for the 6-8 block estimate - Severity: Major
* **Reviewer Lens:** all five (`egm-implementation-readiness` rated the estimate a Nit for coding but important for planning)
* **Affected Scope:** L28, L50, L57, L67, L78, L108, L120, L132-L141
* **Discrepancy Description:** 6-8 x 25 minutes is about 2.5-3.3 hours. In that time the design promises:
  * FastAPI with SSE, a durable worker and migrations;
  * four views with keyboard navigation, a 360 px layout, light and dark themes and ARIA live regions;
  * import with progress;
  * Settings with diffs;
  * a cost counter;
  * a weekly chart;
  * token auth;
  * Playwright.

  The project's commit rule (pytest, ruff and mypy must pass on every block) adds time. None of the Blockers is costed. Reviewers estimated 14-20 blocks for the scope as written.
* **Rationale & Recommendation:** Panel-consensus v1 core:
  * `rsi serve` with a token;
  * a review queue as the default view, with a triage box, the card, LLM/learned badges, keyboard confirm/correct and undo;
  * a Learning view: new corrections since the last attempt, one agreement number with its bias caveat, thresholds in words, learner share, a guarded improve button and history;
  * API tests plus the optional smoke test.

  Defer: Settings editing, Import (the CLI has `rsi triage --jsonl`), the cost counter, the "Why" panel, the chart, themes, 360 px, roles, and auto-run. Re-estimate after Draft 2.

### M9. Import has no format, limits or progress mechanism - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design`, `egm-zoom-out` (Nit: defer)
* **Affected Scope:** L50, L95; app.py:202-237; cli.py:23-29
* **Discrepancy Description:** `triage()` handles a whole batch and commits at the end, so a progress bar has nothing to report. One failing item loses the batch. On a single worker, chat posts queue behind a large import. Several things are unspecified:
  * maximum bytes, lines and text length;
  * the "lines" format, and how malformed JSONL is handled (the CLI raises uncaught errors);
  * the author of imported items;
  * whether imported items appear in the feed;
  * whether two imports can run at once.

  Reused stored ids return old rows even when the text differs.
* **Rationale & Recommendation:** Defer import to v1.1. If kept, specify limits (413/422), per-line errors, chunked commits with progress events, priority for chat over import, and one import at a time.

### M10. The cost counter has no data source - Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`, `egm-design` (Major); `egm-zoom-out` (Nit)
* **Affected Scope:** L67; providers/bedrock.py:56-58, providers/bedrock.py:102; app.py (no call log)
* **Discrepancy Description:** Bedrock returns `cost_usd` per response, but app.py never stores provider responses. The research `budget.py` and `cache.py` are not used by the app. "Calls and dollars this month" therefore can't be computed.
* **Rationale & Recommendation:** Drop it from v1, or add a `calls` table (at, model, tokens, cost) written by a provider wrapper and list it as a change.

### M11. The SSE contract is undefined, yet a test asserts event order; or cut SSE - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness` (Blocker), `egm-zoom-out` (cut it), `egm-design` (Nit)
* **Affected Scope:** L72, L78, L99, L114
* **Discrepancy Description:** Missing pieces:
  * event names and payloads;
  * event ids and Last-Event-ID replay;
  * a heartbeat;
  * reconnect and refetch behaviour;
  * how the stream authenticates (cookie only).

  "SSE event order" (L114) can't be tested without a defined order and a way to test an infinite stream with TestClient. CLI writes never reach SSE clients. For one user, a synchronous POST that returns the card, plus short polling, gives the same experience with no stream, no broker and less cross-thread state. Severity was split between Blocker and cut-it, so it is rated Major: it becomes a Blocker only if SSE stays.
* **Rationale & Recommendation:** Decide with B5. For single user, drop `/api/events` and poll. If SSE stays, add an event table:
  * `message.created`, `triage.done`, `triage.failed`;
  * `ticket.reviewed`;
  * `import.progress`;
  * `improve.started`, `improve.done`;
  * `provider.paused`;
  * `settings.changed`;
  * a 15 s ping.

  Also specify monotonic ids, a replay ring, ordering guarantees and the test harness.

### M12. Request and response schemas and error codes are missing - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** L87-L99; app.py:112
* **Discrepancy Description:** The API table gives each endpoint's purpose but not its contract. It does not define:
  * the card fields;
  * the filter names and values;
  * pagination defaults and limits;
  * the import body;
  * the response bodies;
  * validation of `by`/`author`;
  * status codes.

  `AppError` covers both "unknown ticket" (which should be 404) and "bad area" (which should be 422). Acting on a ticket that is still pending should be 409.
* **Rationale & Recommendation:** Add a Pydantic model for each endpoint and an error table: 400, 401, 404, 409 (pending, improve already running, stale edit), 413, 422, 503 (provider paused). Use one error body, `{error, message}`. Expose `from_learner` as two booleans; it is stored as a concatenated string (app.py:227).

### M13. Roles and permissions don't match `team.yaml` and are not specified - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`, `egm-codebase-details` (Nit), `egm-design` (Nit)
* **Affected Scope:** L20-L24, L32, L63, L91-L93, L121; app.py:38-42
* **Discrepancy Description:**
  * `team.yaml` roles are `lead` and `dev`. The design's poster, triager-or-owner and lead are not mapped to them.
  * "Owner" clashes with an area's owner.
  * Only Settings is marked lead-only. It is not stated who can confirm, correct, import or improve.
  * Posters who are not in `people` have no entry in the name menu.
  * The API enforces nothing (L121), and `by` is client-supplied.
* **Rationale & Recommendation:** If B5 keeps multiple users, add a role x action matrix and the people/roles schema, and validate `author`/`by` against `team.people` (422). Label attribution as unverified in the UI. If single user, drop roles from v1.

### M14. The owner is a snapshot taken at triage time and goes stale after a correction - Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-design`, `egm-comprehension`
* **Affected Scope:** L34, L42, L47-L48; app.py:226, app.py:243-253
* **Discrepancy Description:** `tickets.owner` and `tickets.area` are set once at triage time. `correct()` doesn't update them, and team edits don't either. The Queue's owner column and owner filter, and the card after a correction, would show the bot's original routing.
* **Rationale & Recommendation:** GET endpoints return the effective answer: the correction joined over the bot's answer, with owner = `team.owner(effective area)` computed at read time. State that the owner follows the area.

### M15. The Learning metrics are undefined - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-codebase-details`, `egm-implementation-readiness` (Nit), `egm-design` (Nit), `egm-zoom-out` (Nit)
* **Affected Scope:** L56-L59, L96; app.py:117, app.py:283-288
* **Discrepancy Description:**
  * **Agreement rate:** it doesn't exist in the code. It is not defined whether it is joint or per field, whether it compares the final answer or the LLM answer, how chatter, needs-human cases and confirmations count, or how weeks are bucketed (UTC). `corrected_at` moves when a correction is overwritten.
  * **Learner share:** the denominator and the meaning of "decided" are not defined.
  * **Thresholds:** the mapping from `HybridSettings` to the sentence is not defined, including the `NEVER` = 1.01 case.
  * A weekly series on small numbers is noise.
* **Rationale & Recommendation:** Give each metric as a formula or SQL query. For v1, show one agreement number (all time and the last 50) with n and the bias caveat, and leave the chart for later. Read the minimum from `cfg.gate_min_corrections` rather than hard-coding 60.

### M16. The XSS rule is too narrow and there is no CSP - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** L124
* **Discrepancy Description:** "Message text renders as text" covers one source of untrusted text. Others reach the DOM too:
  * team names and descriptions;
  * author names;
  * LLM output fields;
  * the prompt editor;
  * import contents;
  * event payloads.
* **Rationale & Recommendation:** Rule: no `innerHTML` or `insertAdjacentHTML` for any server data; use `textContent` and `createElement`. Send `Content-Security-Policy: default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'` and `X-Content-Type-Options: nosniff`. A static page with no build step makes this easy.

### M17. Triaging one message per call refits everything, and the latency claim ignores it - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-codebase-details`, `egm-implementation-readiness`; `egm-zoom-out` (accept it for v1)
* **Affected Scope:** L79; app.py:204-209; hybrid.py:54-58
* **Discrepancy Description:** Each `triage()` call builds a new provider (boto3 clients per region), a new retriever and a new `Learner`. The `Learner` refits TF-IDF and two logistic regressions over all corrections. The fit cache lives on the discarded instance. "1 to 2 s" covers only the model call, and the refit cost grows toward the roughly 1,000-correction regime the README cites.
* **Rationale & Recommendation:** Keep one provider and one `Learner` on the server (the key cache already supports this), or have the worker drain the queue in batches of up to `workers`. Either way, say which. At minimum, state that the per-call refit is accepted for v1.

### M18. No file list for the plan allowlist, and dependencies are not named - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design` (Nit)
* **Affected Scope:** sections 4 and 6; L76-L77, L115; CLAUDE.md:6; implementation_plan.md:8, implementation_plan.md:495; pyproject.toml:8-14, pyproject.toml:34-35
* **Discrepancy Description:** The project rule is that plan file lists are an exact allowlist, and Stage 8 waits on this design. The design names no modules, static paths or tests. "Two new dependencies" omits `httpx` (needed by TestClient), `python-multipart` (if upload stays), an SSE helper and Playwright. It also gives no pins and doesn't say whether they form a `[web]` extra. How pytest skips the Playwright test is unstated.
* **Rationale & Recommendation:** Add a Files section marking each file new or modified, for example:
  * `src/rsi/server.py`, `src/rsi/static/{index.html,app.css,app.js}`;
  * `src/rsi/app.py` (modified), `src/rsi/cli.py` (modified: the `serve` subcommand), `pyproject.toml` (modified);
  * `tests/product/test_server_*.py`, `tests/browser/test_smoke.py`.

  List the exact dependency pins and the extras group, and name the pytest marker for the browser test.

### M19. Core terms are undefined, the test list doesn't cover the features, and first-run states are missing - Severity: Major
* **Reviewer Lens:** `egm-comprehension` (terms), `egm-implementation-readiness` (tests), `egm-design` (first-run states)
* **Affected Scope:** L3, L9, L35-L36, L56-L60, L112-L116
* **Discrepancy Description:**
  * **Undefined terms:** "gate", "learner", "trust settings" and "corrections" are used without definition. L9 says "the gate improves the bot", but the gate only promotes learner thresholds. Retrieval improves the bot the moment a correction is saved.
  * **Untested behaviour:** the test list (L114) has no tests for:
    * auth, the Host check and CSRF;
    * migration from v0;
    * worker restart and re-queue;
    * provider failure and pause;
    * concurrent improve;
    * import limits;
    * rejecting changes to the protected part of the prompt;
    * not-a-ticket exclusion;
    * duplicate-text messages;
    * XSS rendering;
    * keyboard triage;
    * the architecture test with the new modules.
  * **Missing first-run states:** no workspace yet (does `serve` run init?); fewer than 30 corrections (learner untrained); fewer than 60 (gate skipped); credentials missing at startup.
* **Rationale & Recommendation:** Add a short Background section (LLM with retrieval, learner, trust thresholds, gate rule, owner = area owner) that links to the README, and reword L9. List the tests one per row with their assertions, in the style of `implementation_plan.md`. Map every section 3 feature to a test or to a manual check, and add the empty and first-run states.

---

## Nits (grouped)

**Wording and small undefined behaviours**
* L3: "elephant" and "goldfish reviewers" are process jargon.
* L60: "the learner had never seen" misdescribes cross-fitting (every prediction is cross-fitted). What is held out is threshold selection, so reword it.
* L65: the "diff before saving" doesn't say whether the server or the client computes it.
* L66: `validate_template` does not reject `"""` inside the editable region, which would break the data delimiters (prompt.py:33-43). Add that check for UI edits.
* L95: the "lines" import format (one message per line, no id?) is unstated.
* L110: the live-region announcements will spam during an import; throttle them.

**Small code facts the builder should know**
* `from_learner` is stored as `"area"`, `"priority"`, `"areapriority"` or `"-"` (app.py:227); `needs_human` exists as a column (app.py:99).
* The 0.65 threshold is a valid grid value, and "LLM always decides" corresponds to `NEVER` = 1.01 (hybrid.py:16-17). Learner share already exists in `status()` (app.py:285).
* `gain_points` is already stored in points (app.py:315), while `promotions.corrections` is the total, not the judge size.
* In config, "regions" is `aws_regions` and "dry-run" is `provider: fake` (app.py:88, app.py:160-163). `load_settings` rejects unknown keys.
* CLI writes (`rsi correct`, `rsi improve`) made while the server runs are invisible to live clients unless the clients poll.

**Visual and UX**
* Avatar colours derived from a name are not reliably distinguishable; colour is already not the only signal, so this is fine.
* Themes and 360 px are speculative for a desk-bound triager. Follow `prefers-color-scheme` only if it comes free.

**Scope (YAGNI, optional)**
* Q3 (auto-run the gate) should wait until the "new corrections since the last attempt" floor from M6 exists. The same rule can then trigger it.

---

## Overall verdict: NOT READY

Six blockers stand between this draft and a build:
* B1 (message identity), B2 (threading) and B3 (pending and failed lifecycle) are where the design and app.py disagree.
* B4 (CSRF and DNS rebinding) is a security default.
* B5 (audience) is a user decision that sets scope.
* B6 (the "thin layer" claim and migrations) hides the real backend work.

Suggested order for Draft 2:
1. The user answers Q1 (B5).
2. Make the queue the default view (M1) and cut scope (M8: Settings, Import, the cost counter, "Why", SSE if single user, the chart, themes).
3. Write the message lifecycle and the state table (B1, B3, M3, M4).
4. Pick a threading model and list the `rsi.app` changes and migrations (B2, B6).
5. Specify the token and headers (B4, M16).
6. Add the Files section and the test list (M18, M19), then re-estimate.
