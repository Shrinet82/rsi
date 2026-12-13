# Product design: RSI, a self-hosted agentic ticket system (Draft 2, 2026-12-13)

Author: the elephant. Draft 1 was reviewed in `goldfish_review_product.md` (6 blockers, 15 majors). Section 15 maps every blocker and major to its fix here. Draft 1 was not kept as a file: line references such as "D78" in that review point to Draft 1, not to this text.

**The user's decisions (2026-12-13):**
- A team product on a server or VM.
- Email and password login.
- Its own tickets, so the team doesn't need Jira.
- An MCP-ready architecture, with connectors built later.
- A **Go service with the Python "brain"** (triage, learner, gate).

## 1. Vision and v1 boundary

A team runs `docker compose up -d` and gets a ticket system whose triage agent proposes area, priority and assignee for every ticket, learns from the team's explicit reviews, and changes its own behaviour only through the statistical gate already built and tested.

**v1 (this design, buildable now):**
- login
- users and areas
- tickets with comments and links
- the "My work", "Tickets", "Review" and "Learning" pages
- suggest-mode triage
- self-improvement
- Docker install

**v1.1 and later (architecture defined here, not built in v1):**

| Release | Contents |
| --- | --- |
| v1.1 | the context agent and the MCP client |
| v1.2 | chat |
| later | connectors, live updates (SSE), auto mode, SSO, Postgres |

**Not in scope:** the agent does not fix code or change external systems.

**Alternatives considered:**
- **Plugging into an existing tracker** (Plane, GitLab issues and so on, through connectors only) would be faster to adopt, but cannot own the review loop that produces clean learning data, and the user wants an all-in-one tool. Connectors stay possible (section 11).
- **All-Python** would be faster to build (about 25% less). The user chose Go for the service.

## 2. Architecture

```
browser ──HTTPS──► rsi-server (Go, one static binary)                    rsi-brain (Python 3.12, internal only)
                   ├─ pages: html/template + htmx 2                       ├─ POST /v1/suggest   (LLM + retrieval + learner)
                   ├─ JSON API /api/v1 (API tokens)                       ├─ POST /v1/improve   (the gate)
                   ├─ auth, sessions, CSRF                    ──HTTP──►    └─ GET  /v1/health
                   ├─ job worker (lanes, leases)              bearer       reads SQLite read-only (WAL); writes nothing
                   ├─ the only database writer                token        calls Bedrock (boto3 ≥ 1.39)
                   └─ (v1.1) context agent + MCP client
                            │
                   /data/rsi.db (SQLite, WAL) ◄── a shared volume ──┘
```

- **Go owns all writes.** The brain is stateless apart from in-memory caches. It reads the tables it needs read-only (`mode=ro` URI, `busy_timeout=5000`) and returns results, and Go stores them. There is one writer process, so there are no cross-language write races.
- **The brain's caches** (the TF-IDF retriever and the learner) are keyed by `corpus_version`, a counter Go increments on every correction change and passes in each request. A changed version means a refit; an unchanged one means reuse. This fixes the earlier "rebuilt every call or stale" problem.
- **The contract is versioned:** every brain request carries `schema_version`, and the brain refuses a mismatch with 409. Its read access is listed exactly in section 4.
- **Deployment:**
  - Two images from this repo: `ghcr.io/shrinet82/rsi-server` (about 20 MB) and `ghcr.io/shrinet82/rsi-brain` (about 450 MB).
  - One compose file with a shared `/data` volume. The brain has no published port.

## 3. Mapping from today's code

| Today (`rsi.app` workspace) | v1 |
| --- | --- |
| `team.yaml` areas and owners | the `areas` table (default assignee = a user); admin page |
| `team.yaml` people and ranks | the `users` table (role: admin, member, viewer); ranks dropped |
| `team.yaml` priorities | fixed P1, P2, P3 in v1 |
| `prompt.md` | the `prompt` row (editable region only), seeded from the generic template in `rsi.app` |
| `config.yaml` provider keys | environment variables (secrets and deployment settings); the gate's tuning keeps `rsi.app.DEFAULTS` and can be overridden by env |
| `rsi.app.Workspace.triage/improve` logic | `rsi.brain.service` (extracted; `rsi.app` and the CLI keep working as **rsi-lite**, a local single-user mode on its own database; there is no migration from an rsi-lite database to v1) |
| ticket text | `title + "\n\n" + body`, cut to 4,000 characters (the same rule for suggesting, retrieval, learning and gate rows) |
| string ticket ids | integer `tickets.id`; the brain uses `label_id = "t" + id` (fixes `triage/core.py:46`, which joins ids as strings) |

**The prompt for created tickets** (Draft 1's M3):
- Tickets created on purpose are tickets, so the brain uses a **ticket prompt** that asks only for area and priority. `is_ticket` is forced to true. The existing chatter check is kept for v1.2's chat-to-ticket.
- A provider error returns HTTP 503 from the brain. The job retries, and the error is never stored as a suggestion.
- An answer the LLM couldn't validate after its retry is stored as `needs_human` with no fields and shown as "agent couldn't decide". In the gate such rows count as LLM-wrong, exactly as today's `joint_oks` does.

## 4. Data model (SQLite, WAL; Go migrations `server/migrations/NNNN_*.sql`)

```sql
CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  password_hash TEXT, role TEXT NOT NULL CHECK (role IN ('admin','member','viewer')),
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE one_time_tokens (token_hash TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('setup','invite','reset')),
  user_id INTEGER REFERENCES users(id), expires_at TEXT NOT NULL, used_at TEXT);
CREATE TABLE sessions (id_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL,
  created_at TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE api_tokens (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, revoked_at TEXT);
CREATE TABLE areas (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT NOT NULL,
  default_assignee_id INTEGER REFERENCES users(id), archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK (status IN ('open','in_progress','blocked','done','wont_do')),
  area_id INTEGER REFERENCES areas(id), priority TEXT CHECK (priority IN ('P1','P2','P3')),
  assignee_id INTEGER REFERENCES users(id), reporter_id INTEGER NOT NULL REFERENCES users(id),
  source TEXT NOT NULL CHECK (source IN ('web','api')), version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE ticket_links (from_id INTEGER NOT NULL REFERENCES tickets(id), to_id INTEGER NOT NULL REFERENCES tickets(id),
  kind TEXT NOT NULL CHECK (kind IN ('relates','blocks','duplicates','parent_of')), created_by INTEGER NOT NULL,
  created_at TEXT NOT NULL, PRIMARY KEY (from_id, to_id, kind), CHECK (from_id != to_id));
CREATE TABLE comments (id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  author_id INTEGER REFERENCES users(id), is_agent INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE events (id INTEGER PRIMARY KEY, ticket_id INTEGER REFERENCES tickets(id), actor_id INTEGER, actor_kind TEXT NOT NULL
  CHECK (actor_kind IN ('user','agent','system')), kind TEXT NOT NULL, field TEXT, old TEXT, new TEXT, created_at TEXT NOT NULL);
CREATE TABLE suggestions (id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets(id), ticket_version INTEGER NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('open','accepted','edited','dismissed','superseded')),
  needs_human INTEGER NOT NULL, llm_area TEXT, llm_priority TEXT, area TEXT, priority TEXT, from_learner TEXT NOT NULL,
  p_area REAL, p_priority REAL, settings_json TEXT NOT NULL, corpus_version INTEGER NOT NULL, cost_usd REAL NOT NULL,
  created_at TEXT NOT NULL, UNIQUE (ticket_id, ticket_version));
CREATE TABLE corrections (ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id), suggestion_id INTEGER NOT NULL REFERENCES suggestions(id),
  area TEXT NOT NULL, priority TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('accepted','edited')),
  by_user INTEGER NOT NULL REFERENCES users(id), at TEXT NOT NULL, judged_in INTEGER);
CREATE TABLE trust_settings (id INTEGER PRIMARY KEY, tau_area REAL NOT NULL, tau_priority REAL NOT NULL, since TEXT NOT NULL);
CREATE TABLE improve_attempts (id INTEGER PRIMARY KEY, at TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
  current_json TEXT NOT NULL, candidate_json TEXT NOT NULL, rank_n INTEGER NOT NULL, judge_n INTEGER NOT NULL,
  gain_points REAL, p REAL, trigger TEXT NOT NULL CHECK (trigger IN ('auto','button')));
CREATE TABLE prompt (id INTEGER PRIMARY KEY CHECK (id = 1), editable TEXT NOT NULL, updated_by INTEGER, updated_at TEXT NOT NULL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- schema_version, corpus_version, triage_mode
CREATE TABLE jobs (id INTEGER PRIMARY KEY, lane TEXT NOT NULL CHECK (lane IN ('triage','improve','context')),
  dedupe_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('queued','running','done','failed','cancelled')),
  attempts INTEGER NOT NULL DEFAULT 0, run_after TEXT NOT NULL, lease_until TEXT, last_error TEXT, created_at TEXT NOT NULL);
CREATE TABLE model_calls (id INTEGER PRIMARY KEY, caller TEXT NOT NULL, ticket_id INTEGER, model TEXT NOT NULL,
  input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL, at TEXT NOT NULL);
CREATE INDEX tickets_assignee ON tickets(assignee_id, status);
CREATE INDEX suggestions_open ON suggestions(state, ticket_id);
CREATE INDEX jobs_claim ON jobs(lane, state, run_after);
```

**The brain may read only these:** `tickets` (id, title, body), `areas` (name, description, archived), `corrections`, `suggestions` (llm_area, llm_priority, needs_human, for gate rows), `trust_settings`, `prompt`, `meta`. Any other read is a contract violation.

**State machines:**
- **Ticket status:** any to any, by members. `done` and `wont_do` set nothing special for learning (Draft 1's "closing makes it final" is removed).
- **Suggestion:** `open` → `accepted` | `edited` | `dismissed`. Any open suggestion becomes `superseded` when a newer one exists for a later ticket version (a title or body edit enqueues re-triage only while no correction exists).
- **Job:** `queued` → `running` (lease) → `done` | `failed` (after attempts) | `cancelled`. An expired lease returns to `queued` (see section 7 for idempotency).

**Event kinds:** `created`, `field_changed`, `status_changed`, `commented`, `linked`, `unlinked`, `suggested`, `suggestion_accepted`, `suggestion_edited`, `suggestion_dismissed`, `improve_promoted`, `improve_rejected`.

## 5. Learning data: only explicit reviews count (Draft 1's B1)

- **v1 is suggest-only.** A suggestion never changes ticket fields by itself, so silence never looks like confirmation.
- **Every ticket with an open suggestion is on the Review page.** The review form always shows **both** area and priority, pre-filled with the suggestion. The reviewer either:
  - presses **Accept**, giving `corrections.kind = accepted` with the suggested values; or
  - changes either field and presses **Save**, giving `kind = edited` with both values as submitted (an unchanged field counts as confirmed by the person who saved the form); or
  - presses **Dismiss** ("not a real ticket or can't say"), which creates no correction.
- **Either action that saves sets the ticket's fields** (and the area's default assignee if the ticket has none), as actor `user`.
- **Later edits to area or priority on the ticket page** update the correction to the new values, keeping `kind = edited`, `by_user` and `at`, but only within 14 days of the first correction. After that, edits change the ticket but not the learning data. Late re-routing often reflects work discovered later, not what triage should have said.
- **Tickets created without a suggestion** (the brain was down or the area was set by hand at creation) still get a suggestion job. Fields set at creation are kept, and the suggestion goes to review, so the reviewer judges it against what triage should have said.
- **The bias that remains** is stated on the Learning page: reviewers may accept by habit. The UI shows the agent's suggestion without pre-selecting it as "correct", and the accept rate per reviewer is visible to admins.

## 6. Self-improvement (the gate, unchanged in logic; Draft 1's M4)

- **Rows:** corrections joined to their suggestion's LLM answer (`llm_area`, `llm_priority`, `needs_human`), in the ticket text rule.
- **The split, built on fresh judging:**
  - The **judge set** is every correction whose `judged_in` is null (never used to judge before), and needs **at least 80** of them.
  - The **rank set** is the corrections already judged in earlier attempts, plus 40% of the new ones if fewer than 120 older ones exist. Rank rows are never judge rows in the same attempt.
  - After an attempt, its judge rows get `judged_in = attempt id`.
  - Each attempt is therefore tested on data no earlier attempt has seen, so repeated attempts don't reuse the same test data. The false-promotion rate per attempt stays at most alpha (0.05), and a promotion also needs the +2 points minimum gain.
- **The learner's predictions for gate rows are cross-fitted** (5 folds), as in `rsi.app` today.
- **Triggers:**
  - **Automatically,** when 80 unjudged corrections exist.
  - **By button,** under the same condition, since the button cannot run without 80 fresh rows.
  - **Single-flight:** one `improve` job at a time (`dedupe_key = 'improve'` while queued or running).
- **On promotion,** Go inserts a new `trust_settings` row, records the attempt and bumps nothing else. Every attempt is shown on the Learning page with its rank and judge sizes.

## 7. Jobs (Draft 1's B5 and M6)

- **Lanes and workers:**

  | Lane | Workers | Timeout |
  | --- | --- | --- |
  | `triage` | 3 | 60 s |
  | `improve` | 1 | 10 min |
  | `context` (v1.1) | 1 | 4 min |

- **Claiming a job:**
  - `UPDATE jobs SET state='running', lease_until=now+timeout+30s, attempts=attempts+1 WHERE id=(SELECT id ... WHERE lane=? AND state='queued' AND run_after<=now ORDER BY id LIMIT 1) RETURNING ...`
  - It runs inside the writer lock. Go uses one `*sql.DB` writer with `MaxOpenConns=1` for writes, and a separate read pool. Both use `_txlock=immediate` and `busy_timeout=5000`.
  - The worker extends the lease every 20 s while running. A lease expires only if the process died, so a job never runs twice while alive.
- **Idempotency:**
  - **Triage** writes `suggestions` with `UNIQUE (ticket_id, ticket_version)`, so a repeat is a no-op.
  - **Improve** is single-flight, and the attempt row is written in the same transaction as the `judged_in` marks.
  - **Context** (v1.1) writes its comment with a `dedupe_key` in the comment's metadata.
- **Retries:**
  - A brain 503 or throttling reschedules with backoff (30 s, 2 min, 10 min, 1 h) **without** counting toward attempts. Throttling is reported by the brain as `{"retry_after": s}`.
  - Other errors count, and after 3 attempts the job is `failed`. Failed jobs show on an admin "Jobs" panel with Retry.
- **Cost:** every model call is stored in `model_calls`, and suggestions store their cost. With `RSI_MONTHLY_BUDGET_USD` (default 20), triage pauses (jobs wait) when the month's total reaches it. An admin banner says so.

## 8. Pages, routes and the API

All pages are server-rendered (`html/template`, auto-escaped) with htmx 2 for partial updates. There is no SSE in v1: pages refresh their lists every 30 s with htmx polling. Text search is SQLite FTS5 over title and body.

| Route | Purpose |
| --- | --- |
| `GET /setup?token=`, `POST /setup` | first admin (section 9) |
| `GET/POST /login`, `POST /logout`, `GET/POST /invite?token=` | auth |
| `GET /` | My work: assigned to me by status; unassigned in areas I'm the default for |
| `GET /tickets`, `GET /tickets/new`, `POST /tickets` | list (filters, search), create |
| `GET /tickets/{id}`, `POST /tickets/{id}` | view, edit fields (`version` check: 409 on a stale edit) |
| `POST /tickets/{id}/comments`, `POST /tickets/{id}/links`, `POST /tickets/{id}/links/delete` | comments, links |
| `GET /review`, `POST /review/{suggestion_id}` (action = accept, save, dismiss) | the review queue |
| `GET /learning`, `POST /learning/improve` | learning page, improve button |
| `GET /admin/users`, `/admin/areas`, `/admin/prompt`, `/admin/jobs`, `/admin/tokens` (with their POSTs) | admin |
| `GET /healthz` | liveness (exempt from the Host check and auth) |
| `/api/v1/tickets` (GET, POST), `/api/v1/tickets/{id}` (GET, PATCH), `/api/v1/tickets/{id}/comments` (POST) | API: bearer API token only, no cookies and no CSRF |

The ticket page shows links grouped by kind (blocks, blocked by, relates, duplicate of, parent, children). "Possibly related" (similar tickets) is deferred to v1.1.

## 9. Authentication and security (Draft 1's M7 and M8)

- **Passwords:** argon2id (`golang.org/x/crypto/argon2`; m=64 MiB, t=1, p=4), at least 12 characters, checked against a bundled list of 10,000 common passwords.
- **Sessions:**
  - A 32-byte random id. Only its SHA-256 hash is stored.
  - The cookie is `rsi_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`, with `Secure` set **when `RSI_BASE_URL` starts with `https://`** (not by request inspection, which fails behind a proxy).
  - The idle timeout is 14 days (`last_seen`), the absolute limit 30 days, and logging out deletes the row.
- **CSRF:** every cookie-authenticated POST must carry the session's `csrf` value, as a hidden form field or the `X-CSRF-Token` header for htmx. Bearer API requests never accept cookies, so they need no CSRF.
- **Rate limits:** per account and per client IP, 5 failures in 15 minutes, then a 15-minute lockout for that pair. Client IP is the socket address, or `X-Forwarded-For` only from `RSI_TRUSTED_PROXIES` (a CIDR list).
- **First run:**
  - While no admin exists, the server creates a `setup` one-time token (valid 24 h, stored hashed) and logs `setup link: {RSI_BASE_URL}/setup?token=...` once per start.
  - Using it creates the admin and marks the token used.
  - `rsi-server setup-link` prints a fresh one: `docker compose exec rsi-server rsi-server setup-link`.
- **Invites and resets:** admin-created single-use tokens, valid 72 hours and stored hashed. The admin copies the link (there's no email sending in v1).
- **API tokens:** shown once, stored hashed, revocable, and scoped to the creating user's role.
- **Headers and checks:**
  - The Host header must match `RSI_BASE_URL`'s host (`/healthz` exempt). This stops DNS rebinding.
  - CSP: `default-src 'self'; script-src 'self'; img-src 'self'; frame-ancestors 'none'`. htmx is served from the binary (embedded).
  - Markdown is rendered by goldmark with raw HTML disabled, and image and link URLs are restricted to `http`, `https` and relative (no `data:`). External images are not loaded (shown as links), so no data leaks through an image.
- **Secrets:** environment variables only. The brain token `RSI_BRAIN_TOKEN` is generated into `.env` at install. Nothing secret is logged.

## 10. Installation (Draft 1's M9)

```bash
mkdir rsi && cd rsi
curl -fsSL https://raw.githubusercontent.com/Shrinet82/rsi/main/deploy/install.sh | sh   # read it first: it only writes files here
# install.sh downloads docker-compose.yml and .env.example, writes .env with RSI_SECRET_KEY and RSI_BRAIN_TOKEN generated,
# and asks for RSI_BASE_URL (default http://localhost:8080) and the model credentials
docker compose up -d
docker compose logs rsi-server | grep "setup link"
```

- **The manual path** (no script) is documented step by step: copy `.env.example` to `.env`, fill in 4 values, then `docker compose up -d`.
- **Model credentials (one of):**
  - `AWS_BEARER_TOKEN_BEDROCK` (a Bedrock API key; needs boto3 ≥ 1.39, so the brain pins a 2026 boto3);
  - `AWS_ACCESS_KEY_ID` plus `AWS_SECRET_ACCESS_KEY` plus `AWS_REGION`;
  - a mounted `~/.aws` with `AWS_PROFILE`, shown as a commented volume line in the compose file.
- **HTTPS:** an optional `caddy` profile (`docker compose --profile https up -d` with `RSI_DOMAIN`) gets certificates automatically. Otherwise the docs show a reverse-proxy snippet.
- **Health:** the compose file has healthchecks for both services (`/healthz` and `/v1/health`). The server waits for the brain before enqueueing triage (jobs simply wait).
- **Upgrades:** `docker compose pull && docker compose up -d`. The server runs migrations at start, after an online backup to `/data/backups/rsi-YYYYmmdd-HHMM.db` (the last 10 are kept).
- **Backup:** `docker compose exec rsi-server rsi-server backup` (the online SQLite backup API), plus a documented cron line.
- **Images:** a GitHub Actions workflow on tags builds amd64 and arm64, runs the tests and an install smoke test (compose up, setup, login, create a ticket, suggestion appears with the fake provider), then pushes to GHCR.

## 11. Agent and MCP (v1.1, architecture only in v1; Draft 1's B3 and B4)

- **In Go:** the agent uses `aws-sdk-go-v2/service/bedrockruntime` Converse with `toolConfig` (multi-turn tool use), and the MCP client uses the official `github.com/modelcontextprotocol/go-sdk`. The Python `ModelProvider` interface is not involved.
- **Servers come from a file, never the UI:** `/config/mcp.yaml`, mounted read-only, edited by whoever runs the server. The admin UI only shows the servers and their tools and lets the admin enable or disable allowlisted tools.
  ```yaml
  servers:
    grafana:
      transport: http
      url: http://grafana-mcp:8000/mcp
      secrets: {Authorization: RSI_MCP_GRAFANA_TOKEN}   # header -> env var; only RSI_MCP_* names allowed
      tools: [query_prometheus, search_loki_logs]        # anything not listed is never offered to the model
  ```
  - The stdio transport is allowed only in this file, so no UI path can run a command.
  - Secrets are only env vars named `RSI_MCP_*`.
  - URLs come only from the file, so the person who controls the server controls the targets.
- **The context agent's limits:**
  - 6 tool calls, 45 s per call, 3 min in total.
  - 8 KB of each tool result is sent to the model, and 30,000 input tokens per run.
  - 10 runs per user per day.
  - It counts toward `RSI_MONTHLY_BUDGET_USD`.
- **What it can do:** read allowlisted tools and write **one comment** (marked "agent", with its tool calls listed and linked to a `tool_calls` record). It cannot edit fields, status, links or any other ticket.
- **Prompt injection** (from ticket text or tool results) can therefore at worst produce a misleading agent comment, clearly labelled. It cannot leak data through images (section 9) or act anywhere. Tool results are wrapped as data in the prompt as a second layer, not as the control.
- **Connectors** (later) implement `Poll(ctx) ([]Inbound, error)`, run in the `context` lane's sibling `connector` lane, and create tickets with `source = 'connector'` (a migration adds the value).

## 12. Repository layout and dependencies

```
server/                     Go 1.23 module github.com/Shrinet82/rsi/server
  cmd/rsi-server/main.go    serve | setup-link | backup | migrate
  internal/{auth,tickets,review,learning,jobs,brain,store,web,admin}/
  migrations/0001_init.sql  web/templates/*.html  web/static/{htmx-2.0.4.min.js,app.css}
src/rsi/brain/              Python: service.py (suggest, improve, extracted from rsi.app), api.py (FastAPI), store.py (read-only queries)
src/rsi/app.py, cli.py      rsi-lite (unchanged behaviour; calls rsi.brain.service)
deploy/                     docker-compose.yml, .env.example, install.sh, Caddyfile, Dockerfile.server, Dockerfile.brain
.github/workflows/          ci.yml (Go + Python tests), release.yml (images on tags)
```

- **Go dependencies** (pinned in `go.mod`):
  - `github.com/go-chi/chi/v5`
  - `modernc.org/sqlite` (pure Go, static binary)
  - `golang.org/x/crypto`
  - `github.com/yuin/goldmark`
  - v1.1: `aws-sdk-go-v2`, `modelcontextprotocol/go-sdk`
- **Python:**
  - `requires-python` widens to `>=3.10,<3.13`. CI tests 3.10 (research reproducibility) and 3.12 (the brain image).
  - The brain adds `fastapi` and `uvicorn` (pinned).
  - The brain image pins boto3 ≥ 1.39. The research lock stays at 1.35.49, and the brain gets its own lock group.

## 13. Tests (exit checks per milestone)

- **Go:**
  - Migrations (fresh database plus each upgrade step).
  - Auth (hash and verify, lockout after 5 failures, session idle and absolute expiry, CSRF rejects a missing or wrong token, the `Secure` flag follows `RSI_BASE_URL`, setup token single-use and expiry).
  - Jobs (claim, lease extension, crash recovery re-runs exactly once, 503 backoff doesn't count attempts, triage idempotency).
  - Review (accept, save and dismiss produce the corrections in section 5; the 14-day rule).
  - Tickets (version conflict 409, links unique and no self-link).
  - API tokens (cookies ignored on `/api`).
- **Python:**
  - `rsi.brain.service` with the fake provider: suggest returns the hybrid answer; corpus_version caching.
  - Improve: fresh-judge rule, at least 80 judge rows, single row usage.
  - The read-only store refuses writes.
  - The existing 331 tests stay green.
- **Contract:** a Go test runs the brain (fake provider) in CI and checks suggest and improve end to end through HTTP, plus the schema_version mismatch giving 409.
- **Install:** the CI smoke test from section 10.

## 14. Milestones (25-minute blocks; Draft 1's M1)

| # | Milestone | Ends with | Blocks |
| --- | --- | --- | --- |
| 1 | **Skeleton** | Go module, migrations, store, `serve`, `/healthz`, Dockerfiles, compose, CI; the setup link and login; one admin can log in inside Docker | 6 |
| 2 | **Brain** | `rsi.brain` extracted from `rsi.app` (rsi-lite still green), FastAPI, the contract test | 4 |
| 3 | **Tickets** | areas, tickets, comments, links, My work, list and search, version checks | 6 |
| 4 | **Review and learning** | triage jobs, Review page, corrections, improve (fresh-judge), Learning page, cost and budget | 5 |
| 5 | **Polish and release** | invites, API tokens, admin jobs panel, `install.sh`, install docs, GHCR release, the README rewrite | 4 |

- **v1 total:** about **25 blocks.** Each milestone is committed and usable. The first release candidate comes after milestone 4.
- **v1.1** (agent and MCP): about 6 blocks. **v1.2** (chat): about 4 blocks.

## 15. Answers to the product review (`goldfish_review_product.md`)

| Finding | Where fixed |
| --- | --- |
| B1: biased corrections, auto-mode silence | section 5: suggest-only v1, explicit review with both fields, kind and provenance, 14-day rule; auto mode deferred |
| B2: no mapping from `rsi.app`; integer ids crash | section 3 (mapping table, text rule, `label_id`), section 12 (rsi-lite kept, no v0 migration) |
| B3: tool use vs `ModelProvider`; Bedrock API key | section 11 (agent in Go with the Go SDK), section 10 (brain pins boto3 ≥ 1.39) |
| B4: MCP safety | section 11 (file-only servers, `RSI_MCP_*` secrets, allowlist, comment-only, no image loads) |
| B5: job leases and idempotency | section 7 |
| B6: no DDL, routes, files, pins, tests | sections 4, 8, 12, 13 |
| M1: M1 too large, setup last | section 14 (login and Docker first) |
| M2: premature scope, no alternatives | section 1 (v1 boundary, alternatives) |
| M3: is_ticket and needs_human for created tickets | section 3 (ticket prompt, errors retry, needs_human rows) |
| M4: repeated testing, single-flight | section 6 (fresh-judge rule, single-flight) |
| M5: SQLite details | sections 2 and 7 (one writer pool, read pool, immediate tx, busy_timeout, the brain read-only) |
| M6: one lane; cache rebuilds | section 7 (lanes), section 2 (corpus_version) |
| M7: auth behind a proxy, tokens | section 9 |
| M8: CSRF vs API tokens; no API | sections 8 and 9 |
| M9: Docker traps | section 10 (`install.sh` generates keys; credentials options; `/healthz` exempt) |
| M10: SDK runtime, pins, Python 3.10 end of life | section 12 |
| M11: state machines, events, Q1/Q2 | section 4 (state machines, events); Q1 answered (suggest-only v1); Q2: one workspace per install in v1 |
| M12: overstated fixes | this table points at the mechanisms, not intentions |
| M13: cost controls | sections 7 and 11 (numbers, `model_calls`, monthly budget) |
| M14: SSE contract | SSE removed from v1; htmx polling every 30 s |
| M15: undefined terms, related tickets, first run | sections 3, 8 ("possibly related" deferred), 9 (first run) |

## 16. Open questions for the user

1. Is the monthly model budget default of $20 right? At about $0.0001 per triage, that's about 200,000 tickets.
2. Is the 14-day window for late edits counting as learning data right, or should it be shorter (7 days)?
