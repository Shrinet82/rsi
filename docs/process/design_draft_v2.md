# RSI Agent: A Triage Bot That Improves Its Own Prompt, Tested in a Simulator

*   **Author:** Shashwat Pratap Singh
*   **Status:** Draft 2 (revised after the first Goldfish review; second review pending)
*   **Date:** 2026-12-11
*   **Approvers:** Shashwat Pratap Singh (author and sole approver)

## Overview

This document designs a bot that sorts incoming team tickets and then improves its own sorting prompt from the corrections people make. "RSI" in the project name stands for recursive self-improvement. This design only earns that word if a later experiment passes a stated test (Stage 5). Until then the project is called a gated self-improvement loop.

The bot reads a chat message that describes a problem. It decides three things: the **area** the ticket belongs to (for example `billing`), its **priority** (`P1`, `P2` or `P3`), and, from a lookup table, the **owner**. When a person corrects the bot, the correction is stored. After enough verified corrections, a separate optimizer process proposes a new version of the triage prompt. A promoter accepts the new prompt only if it beats the old one on tickets the optimizer never saw.

The first build runs entirely in a **simulator**: public bug reports stand in for tickets, a hidden policy defines the correct answers, and a scripted human corrects the bot. There is no real chat platform, GitHub or cloud hosting in the first build.

### Terms used in this document

| Term | Meaning |
| --- | --- |
| Simulator | The program that feeds tickets to the bot, holds the correct answers, and plays the human who corrects the bot. |
| Hidden policy | A versioned table that maps a ticket's source fields to the correct area, priority and owner. Only the simulator reads it. |
| Drift | A scheduled change to the hidden policy, so that the correct answers change mid-run. |
| Arm A | Control: a fixed hand-written prompt (`baseline`), never changed. |
| Arm B | Control: the same `baseline` prompt plus the 8 most similar previously corrected tickets added to each request. No optimizer. |
| Arm C | Treatment: the full loop (optimizer, gate, promotion). |
| Optimizer | The process that writes candidate prompts. It has no credentials. |
| Promoter | The process that tests candidates and, if one passes, makes it the active prompt. |
| Seed set / Gate set / Audit set | Three disjoint groups of tickets with known correct answers. The optimizer sees the seed set and the corrected stream tickets. The promoter scores candidates on the gate sets. The audit set is read only to report results. |
| Goodhart effect | A score that is used to pick winners stops measuring quality, because winners are picked for fitting the score. The three-set design exists to limit this. |
| DSPy | A Python library that automatically tunes prompts. Whether it is used depends on Stage 0 (see Open Questions). |
| Scope 1 to 4 | The four stages of the original idea: 1 triage bot, 2 self-compiling wiki, 3 gated prompt loop, 4 skill synthesis and self-editing optimizer. This design builds 1 and 3, defers 2 and 4a, and treats 4b as exploratory (Stage 5). |

### Decisions carried in from earlier work

These were decided in the brainstorm step and are summarized so this document stands on its own:

1.  The goal is to **demonstrate** that a gated self-improvement loop works, not to ship a team product first.
2.  Data comes from a simulator built on public ticket text. Real chat and GitHub integration comes last.
3.  The model is reached through the author's ChatGPT login, using OpenAI's Codex command-line tool, as in the author's earlier project Shipyard. If Stage 0 shows this does not work well enough, the model or the access method changes (see Open Questions).
4.  Ownership is hybrid: a human-owned `team.yaml` plus a seniority rule for overrides, with a separate permissions module that is not part of the loop.

## Motivation and Problem Statement

**Who benefits and why.** A small team that routes tickets by hand loses time to misrouted tickets. A bot can route most of them, but every wrong route is corrected by a person and the knowledge is lost. The author wants the corrections to improve the bot automatically, without the bot being able to damage itself or the team's setup.

**Research question.** On a simulated team whose rules change over time, does a prompt that is rewritten from verified corrections and promoted only through a statistical gate classify tickets more accurately than (A) a frozen prompt and (B) a frozen prompt with retrieved examples, once the rules have changed?

**Success looks like** (all stated before any result is seen, in `experiment/PREREG.md`): arm C beats both controls on the audit set by at least 4 points of joint accuracy (defined below) after each drift, over at least 5 seeds. A finding that B matches C is a valid and useful result: it means the optimizer is not worth its cost.

**Why this is hard.** Three problems shape the whole design:

1.  **Too few labels.** A real small team produces tens of corrections in months. The simulator produces enough, and the document says openly that results come from a simulation.
2.  **A rising score can be an illusion.** If a candidate is chosen because it scores highest on the same set night after night, the score rises through selection, not learning. The design uses separate selection and confirmation sets, a statistical test with a correction for several candidates, and control arms.
3.  **Untrusted text reaches a program that edits prompts.** The optimizer reads ticket text. The design limits what it can write, keeps credentials away from it, and states the risk that remains.

## Goals

*   **G1.** Build a triage bot (Scope 1) that runs against the simulator through a narrow chat interface, produces an issue record with area, priority and derived owner, and stamps every decision with a decision ID and prompt version.
*   **G2.** Build the hybrid ownership model: `team.yaml`, a seniority rule for overrides, and a proposal mechanism for ownership changes that a human applies. The permissions dashboard is a separate module built after the Stage 3 result (Stage 4).
*   **G3 (hypothesis to test).** Show whether arm C beats arms A and B on the audit set by at least 4 points after each drift, at the criterion in `experiment/PREREG.md`. The goal is to run this test honestly, not to produce a win. If it fails, the result is reported as a failure.
*   **G4.** Build the safety controls into the loop from the start: write allowlist, separate-user optimizer, budgeted model gateway, call caps, kill switch, version-pointer rollback and live-regression revert.
*   **G5 (exploratory, conditional on G3).** Test whether editing the optimizer's own instructions improves results on unseen episodes (Stage 5). The word "recursive" is used only if this passes its stated criterion.
*   **G6.** Keep the chat and ticket-tracker boundaries narrow enough that a real Slack or Discord adapter and a GitHub adapter can replace the simulator later without changing triage code. This is checked by one test: the triage package imports nothing from the simulator.

## Non-Goals

*   Real chat platform, real GitHub, AWS hosting and scheduled GitHub Actions runs (Stage 6, after the loop works).
*   The self-compiling wiki (Scope 2) and the docs question-answering feature. Deferred: they do not serve the research question.
*   Skill synthesis (Scope 4a). Deferred for the same reason.
*   Dashboard login and multi-user hosting.
*   Any claim that results transfer to a real team.

## Critical User Journeys (CUJs)

### CUJ 1: Triage a ticket (Stage 1)

*   **Given**: The simulator posts a message; `team.yaml` and the active prompt bundle are loaded.
*   **When**: The bot receives it.
*   **Then**: If the message describes a problem, the bot returns an issue record (schema in Data Model) and logs a decision row. If the model's answer is invalid (not in the closed sets), the bot retries once, then sets `needs_human = true` and assigns nothing. If the message is not a ticket (greeting, chatter), no issue is created.

### CUJ 2: Human override with seniority (Stage 1)

*   **Given**: The bot assigned a ticket; the assignment's setter is the bot (rank 0).
*   **When**: A person reassigns the ticket.
*   **Then**: The authority rule in the decision table below gives one of three outcomes: `applied`, `contested` or `rejected`. Each is stored with the actor, rank and reason. Contested overrides wait for a person who outranks the current setter.

### CUJ 3: Improvement run (Stage 3)

*   **Given**: The seed set exists, at least 15 new verified labels have arrived since the last run, at least 1 simulated week has passed since the last run, no drift freeze is active, and `state/KILL` does not exist.
*   **When**: The experiment runner starts an improvement run (this document uses "run" only for this; a full replay of one arm over 20 weeks is an "episode").
*   **Then**: The optimizer writes 3 candidate prompts to quarantine. The promoter scores them on gate set A, picks the best that passes, confirms it on gate set B, and, if it passes both, makes it active. Every step is written to the database.

### CUJ 4: Drift and recovery (Stage 3)

*   **Given**: The simulator applies a drift event (schedule in Parameters).
*   **When**: The bot's answers start to disagree with the new policy.
*   **Then**: The simulated admin applies the roster or area change the same simulated day (audited, not done by the optimizer). Improvement runs pause for 1 simulated week while gate sets A and B are rebuilt from the new policy. Recovery is measured on the live stream: the number of tickets after the drift until the rolling 100-ticket joint accuracy is within 3 points of its pre-drift value. The audit set is read at the drift boundary and at the end.

### CUJ 5: A bad promotion is reverted (Stage 3)

*   **Given**: A new prompt was promoted and no drift event occurred in the previous 2 simulated weeks.
*   **When**: The override rate over the next 60 tickets exceeds the previous 60-ticket rate by 15 points or more.
*   **Then**: The promoter moves `ACTIVE` back to the previous bundle, blacklists the reverted bundle, and logs the reason. At most one revert is allowed per 3 simulated weeks.

### CUJ 6: Ownership change proposal (Stage 3)

*   **Given**: At least 5 applied overrides in one area within 3 simulated weeks reassign tickets to the same person, and that is at least 70% of the area's overrides in the window.
*   **When**: The proposal generator runs after each batch of verified labels.
*   **Then**: It writes a proposal row ("change owner of area X to person Y"). It cannot edit `team.yaml`. In the simulator, the admin actor approves after 1 simulated week and applies the edit through the audited admin writer. At integration, a human approves it. The same mechanism runs in all three arms.

### CUJ 7: Kill switch (Stage 3)

*   **Given**: An improvement run is in progress.
*   **When**: `state/KILL` is created (by hand, or later by the dashboard).
*   **Then**: The model gateway refuses the optimizer's next call, the promoter refuses to promote, and the run ends with status `halted`. Triage continues to serve with the current active prompt.

### CUJ 8: Permissions dashboard (Stage 4)

*   **Given**: Stage 3 has produced a result.
*   **When**: The author opens the local dashboard.
*   **Then**: They can edit roster, ranks and area owners, resolve contested overrides, approve or reject ownership proposals, and create or remove `state/KILL`. Each change is appended to the audit table. The optimizer user has no write path to any of these.

## Technical Plan (Architecture)

### Components and trust boundaries

| Component | Runs as | Can read | Can write | Holds credentials |
| --- | --- | --- | --- | --- |
| Simulator and experiment runner | main user | everything | sim state, results | no |
| Triage service | main user | `team.yaml`, active prompt, provider | decisions table | via provider |
| Model provider (Codex CLI or API key) plus cache | main user | login store | cache table | yes (login store) |
| Model gateway | main user | provider | call counter | via provider |
| Label store and authority checker | main user | decisions, overrides | labels table | no |
| Proposal generator | main user | overrides | proposals table | no |
| Optimizer | separate Linux user `rsi_opt` | optimizer input file only | quarantine folder only | none |
| Promoter | main user | quarantine, gate sets | `prompts/`, promotions table | no |
| Audit reader | main user, invoked only by the runner at preregistered points | audit set | audit results | no |
| Dashboard (Stage 4) | main user, bound to localhost | database, `team.yaml` | `team.yaml` via admin writer, `state/KILL` | no |

The optimizer runs as a different Linux user, as Shipyard did for its agents. Files under `data/`, the login store and the database are mode 700 or 600 and owned by the main user, so `rsi_opt` cannot read them. The optimizer talks to the model only through a unix socket served by the model gateway. The gateway checks the kill switch, applies the call cap, and forwards through the cache and provider. If creating a second Linux user is not possible on the author's machine, the fallback is a rootless container with no mounted data; Stage 0 decides.

```mermaid
flowchart LR
  SIM[Simulator + runner] -->|messages| CHAT[Chat interface]
  CHAT --> TRI[Triage service]
  TEAM[(team.yaml)] --> TRI
  ACT[(prompts/ACTIVE)] --> TRI
  TRI -->|calls| PROV[Provider + cache]
  TRI --> DB[(SQLite, WAL)]
  SIM -->|override events| AUTH[Authority checker]
  AUTH --> DB
  DB --> LBL[Label store]
  LBL -->|optimizer input file| OPT[Optimizer as rsi_opt]
  OPT -->|model calls via socket| GW[Model gateway]
  GW --> PROV
  OPT -->|candidates| Q[(quarantine/)]
  Q --> PRO[Promoter]
  GATE[(gate sets A, B)] --> PRO
  PRO -->|moves pointer| ACT
  PRO --> DB
  RUN[Runner] -->|drift and end only| AUD[Audit reader]
  AUD --> DB
  KILL[state/KILL] --> GW
  KILL --> PRO
  DB --> PROP[Proposal generator]
  PROP --> DB
```

### What the loop can and cannot fix

The model decides **area and priority** from the ticket text and the closed lists of areas and priorities. The **owner** comes from a lookup in `team.yaml` (area to owner, with out-of-office replacement). The optimizer can change only the prompt text. So drift is handled in two different ways:

| Drift type | Example | Visible in ticket text? | Who fixes it |
| --- | --- | --- | --- |
| Reclassification | One area splits in two; a priority rule changes | Yes | The loop (prompt change), after an admin step adds the new area to `team.yaml` |
| Ownership | An area's owner changes | No | The proposal generator suggests it from overrides; the admin applies it. The loop plays no part. |

The area list in the prompt is filled in at run time from `team.yaml`, so adding or renaming an area is an admin step, never an optimizer edit. The measured improvement from the loop is therefore about area and priority classification only. Owner accuracy is reported but is not the loop's claim.

### Ground truth, labels and metrics

*   **Ticket source.** Mozilla Bugzilla bugs (Firefox and Core). Fields used: title and first comment as the ticket text; `component`; `priority` (only bugs with P1, P2 or P3 are used; P4 and P5 are dropped). Bugzilla is public; Stage 0 checks its terms and fetches 6,000 bugs, then removes exact duplicates and near-duplicates (TF-IDF cosine ≥ 0.9).
*   **Hidden policy.** A versioned mapping from Bugzilla component to one of 8 simulated areas, and from Bugzilla priority to `P1`/`P2`/`P3`, plus the area-to-owner table. The correct answers for a ticket are looked up from its source fields through the current policy, so they are real labels that people attached, regrouped by a rule. A drift edits the mapping (for example it moves some components from `billing` to a new `payments` area). The classification is learnable from the text because components correlate with text, and it is not trivial because components are many and the text is noisy.
*   **Fallback data.** If Bugzilla cannot be used, the second choice is the Mendeley Help Desk Tickets set (category, priority, assignee). If neither is usable, the last resort is a template-based synthetic generator with disjoint template families for train and test, and every result is then labeled "synthetic text, weaker evidence".
*   **Joint accuracy (primary metric).** A ticket counts as correct if the bot's area and priority both equal the correct values. A decision with `needs_human = true` counts as incorrect. Non-ticket messages are scored separately as a false-positive rate (an issue created for chatter). Owner accuracy is reported separately.
*   **Label sources by set.** Seed set, gate sets and audit set labels come from the hidden policy directly. This stands in for hand-labeling in a real team; the cost to recreate gate sets A and B at each drift is 240 labels, and that cost is recorded in the results. Stream labels for learning come only from human corrections as played by the scripted human, so they carry the human model's noise. Evaluation of the live stream against the policy's correct answers is done by the runner and is never given to the bot or the optimizer.
*   **Scripted human.** For each streamed ticket where the bot is wrong, the human corrects it with probability 0.70 (30% missed). In addition, 25% of all overrides are non-error reassignments (vacation, load balancing) whose reason is tagged "bot wrong" 10% of the time by mistake. All other reasons are tagged truthfully. These rates are guesses; the verification plan varies them.

### Seniority rule (decision table)

Ranks: `0` bot, `1` junior, `2` mid, `3` senior, `4` lead. Each decision records `set_by_rank`: the rank of whoever last set the assignment (initially 0).

| Case | Rule | Outcome |
| --- | --- | --- |
| Actor not in roster | Always | `rejected` |
| Actor rank > `set_by_rank` | Actor outranks last setter | `applied`; `set_by_rank` becomes actor rank |
| Actor rank = `set_by_rank`, actor is not the last setter | Peer change | `applied`, unless the ticket has already been changed twice in 24 simulated hours, then `contested` |
| Actor rank = `set_by_rank`, actor is the last setter | Self-change | `applied` |
| Actor rank < `set_by_rank` | Junior over senior | `contested`; stored; not applied |
| Contested, later confirmed by anyone with rank > `set_by_rank` | Resolution | `applied` |

Eligibility as a training label: the override was `applied`, its reason is "bot wrong", the actor is the area owner or has rank ≥ 3, and no further change happened in the next 48 simulated hours. Contested overrides never become labels unless resolved as applied and then meeting the same conditions. Out-of-office only affects the owner lookup (it picks the area's backup owner).

### Experiment design

*   All three arms use the same stream, policy, drifts and human model per seed, and the same ownership-proposal mechanism, so they differ only in how the area and priority prompt is produced.
*   All arms start from `prompts/baseline.md`, a hand-written prompt. Arm A never changes it. Arm B adds the 8 most similar corrected tickets (TF-IDF cosine over the seed set and eligible labels, 48-hour settling as in the label rule) to each request. Arm C runs the loop.
*   **What the seed controls:** stream order, human noise draws, and which source tickets fill each set. Model sampling is not seeded; each distinct request is cached with a repeat index, so a repeated episode reuses stored responses.
*   **Model identity.** Every call records the model name, the Codex version and the date. If the model cannot be pinned, arms are run interleaved week by week so that model changes hit all arms, and the audit comparison is made within one calendar window.
*   **Compute.** Arm C uses more model calls than A or B. Results report accuracy and also total calls per arm, and arm C's gain per 1,000 extra calls. No compute-matched control is built; this is a stated limit.
*   **Pre-registration.** `experiment/PREREG.md` is committed to git before any Stage 3 run. It fixes the metric, test, arms, settings and pass rule given in Parameters.
*   **Audit access.** The audit set is read only by `audit_reader.py`, called by the runner at each drift boundary and at the end of each episode. Stage 2 baselines use a separate pre-audit pool, not the audit set. Because the audit set is also needed for repeated seeds, a final untouched audit pool (300 tickets, a different draw) is held back and read exactly once, at the end of Stage 4, for the headline number.

### Optimizer and proposer

The proposer builds each candidate in three steps, using prompt templates in `prompts/templates/proposer_*.md`: (1) summarize the verified corrections into a list of mistake patterns (area confusions, priority confusions) using only structured fields and a 400-character excerpt of the ticket text, quoted as data inside delimiters; (2) ask the model to rewrite the active prompt's instruction text to address the patterns, without adding URLs, tool names or any text copied from tickets; (3) repeat with a different temperature or instruction variant to get 3 candidates. "Proposer instructions" are those template files. There is no separate "critic" component: the promoter's gate plays the critic's role, and the word "critic" is not used again.

If Stage 0 shows DSPy works with the chosen provider, the proposer is replaced by a DSPy optimizer (GEPA or MIPROv2) with the same input, output and gate. If not, the three-step proposer above is the implementation. The rest of the design does not change either way.

### Promotion gate

1.  Each of the 3 candidates and the incumbent are scored on gate set A (120 tickets, joint accuracy, `needs_human` counts as wrong). The incumbent's score is cached per gate version.
2.  A candidate passes selection if its gain over the incumbent is at least 4 points (at least 5 tickets) and a one-sided paired bootstrap (2,000 resamples) gives p < 0.0167 (0.05 divided by 3 candidates). It also fails if any area with at least 15 gate items loses more than 2 items.
3.  The best passing candidate (largest gain) is scored on gate set B (120 different tickets). It must show a gain over the incumbent with one-sided paired bootstrap p < 0.05. This confirmation step limits the winner's curse.
4.  The pointer moves only if both steps pass. Otherwise nothing changes and the failure is recorded.
5.  Because the effective threshold is strict, the loop will rarely promote. The Stage 3 power check measures how often a known-better prompt is accepted and how often a random edit is accepted (see tests). If a known-better prompt is accepted less than 50% of the time, the thresholds are revisited before the experiment is run.

### Rollback and atomic changes

A prompt bundle is a folder `prompts/bundles/NNNN/` holding `prompt.md` and `meta.json`. `prompts/ACTIVE` holds the bundle id. The promoter writes a temporary file and renames it over `ACTIVE`, inside a file lock that also checks `state/KILL`, so a kill and a promotion cannot interleave. Rollback is the same operation pointing at the previous id. `prompts/baseline.md` is human-owned and never edited by any program.

### Kill switch

Source of truth: the file `state/KILL` (existence means halted). The gateway checks it before every optimizer call; the promoter checks it under the promotion lock. It halts the optimizer and promotion. It does not stop triage. The dashboard (Stage 4) creates and removes the same file.

## Data Model

One SQLite database in WAL mode (`state/rsi.db`). The audit and ledger tables are append-only, enforced by triggers that raise on update or delete.

```sql
CREATE TABLE decisions (
  decision_id TEXT PRIMARY KEY,      -- 'd_' || ULID
  ticket_id TEXT NOT NULL,
  arm TEXT NOT NULL, seed INTEGER NOT NULL, sim_time TEXT NOT NULL,
  prompt_bundle TEXT NOT NULL,       -- e.g. '0003'; the 'prompt version'
  prompt_hash TEXT NOT NULL,
  area TEXT, priority TEXT, owner TEXT,
  needs_human INTEGER NOT NULL DEFAULT 0,
  is_ticket INTEGER NOT NULL,
  set_by_rank INTEGER NOT NULL DEFAULT 0,
  model TEXT NOT NULL, call_id TEXT NOT NULL
);
CREATE TABLE overrides (
  override_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL REFERENCES decisions,
  actor TEXT NOT NULL, actor_rank INTEGER NOT NULL, sim_time TEXT NOT NULL,
  new_area TEXT, new_priority TEXT, new_owner TEXT,
  reason TEXT NOT NULL CHECK (reason IN ('bot_wrong','person_unavailable','load','context_changed','other')),
  outcome TEXT NOT NULL CHECK (outcome IN ('applied','contested','rejected')),
  schema_version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE labels (
  label_id TEXT PRIMARY KEY, override_id TEXT NOT NULL REFERENCES overrides,
  ticket_id TEXT NOT NULL, final_area TEXT NOT NULL, final_priority TEXT NOT NULL,
  eligible_at TEXT NOT NULL, used_in_run TEXT
);
CREATE TABLE promotions (
  promotion_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, from_bundle TEXT, to_bundle TEXT,
  gate_a_gain REAL, gate_a_p REAL, gate_b_gain REAL, gate_b_p REAL,
  status TEXT NOT NULL CHECK (status IN ('promoted','rejected','halted','reverted')),
  reason TEXT, sim_time TEXT NOT NULL
);
CREATE TABLE proposals (   -- ownership change proposals
  proposal_id TEXT PRIMARY KEY, area TEXT NOT NULL, new_owner TEXT NOT NULL,
  evidence_override_ids TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('open','approved','rejected')),
  decided_by TEXT, sim_time TEXT NOT NULL
);
CREATE TABLE calls (       -- every model call, also the cache index
  call_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, repeat_index INTEGER NOT NULL DEFAULT 0,
  caller TEXT NOT NULL, run_id TEXT, model TEXT NOT NULL, codex_version TEXT,
  started_at TEXT NOT NULL, duration_ms INTEGER, response TEXT, status TEXT NOT NULL,
  UNIQUE (request_hash, repeat_index)
);
CREATE TABLE runs (run_id TEXT PRIMARY KEY, arm TEXT, seed INTEGER, started_sim_time TEXT,
  status TEXT, calls_used INTEGER, dataset_version TEXT, dataset_hash TEXT, git_commit TEXT);
CREATE TABLE audit_log (   -- append-only: admin edits, kill switch changes, audit reads, promotions
  entry_id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, detail TEXT NOT NULL
);
```

The "ledger" is the union of `runs`, `promotions` and `audit_log`; there is no separate file or weekly digest. A "decision ID" identifies one bot decision; the "prompt version" is `prompt_bundle`; the "prompt hash" is the SHA-256 of that bundle's `prompt.md`.

**Issue record** (the bot's output; JSON): `{"decision_id": str, "title": str (≤120 chars), "area": one of areas, "priority": "P1"|"P2"|"P3", "owner": str|null, "needs_human": bool, "is_ticket": bool}`. The model returns `area`, `priority`, `needs_human`, `is_ticket` and `title` as JSON checked against a schema; the owner is added by the lookup.

**`team.yaml`**:

```yaml
version: 1
areas:
  billing:   {owner: dana, backup: eli}
  platform:  {owner: eli,  backup: dana}
people:
  dana: {role: lead,   rank: 4, ooo: []}
  eli:  {role: senior, rank: 3, ooo: [["2026-03-02","2026-03-06"]]}
priorities: [P1, P2, P3]
```

**Optimizer input file** (JSON lines, one per eligible label): `{"label_id", "predicted_area", "predicted_priority", "final_area", "final_priority", "excerpt"}` where `excerpt` is the first 400 characters of the ticket text, passed through deterministic redaction (emails, URLs and number runs removed). No language model writes any field of this file.

**Interfaces** (signatures only):

```text
ChatAdapter.poll() -> Iterator[InboundMessage]          # message_id, thread_id, author, text, sim_time
ChatAdapter.reply(thread_id, IssueRecord) -> None
ChatAdapter.poll_overrides() -> Iterator[OverrideEvent]
ModelProvider.complete(request: ModelRequest) -> ModelResponse
   # ModelRequest: system, user, json_schema, max_output_tokens, caller, run_id
   # raises ProviderPaused(reason, resume_after)   # cap reached or login expired
   # raises ProviderError(kind) for transient failure
CallBudget.charge(caller, run_id) -> None             # raises BudgetExceeded
```

`Clock` is dropped: simulated time is a field on every event. Caching is a wrapper around `ModelProvider` and is not part of the interface. A paused provider stops the episode, writes its position to the `runs` table, and resumes from the cache with the same command.

## Open Questions

Each question is answered in Stage 0 and recorded in `docs/research/STAGE0.md`. The decision rule is stated here so the answer is applied, not debated.

| # | Question | How Stage 0 measures it | If yes | If no |
| --- | --- | --- | --- | --- |
| Q1 | Can the Codex CLI act as a plain classifier: `codex exec` with a read-only sandbox, `--ephemeral`, `--ignore-user-config`, `--output-schema`, no tools, returning valid JSON? | 50 test classifications; valid-JSON rate and whether any tool call or file access occurs | Use `CodexCliProvider` | Use an API-key provider with a cheaper model; or a local open model through `codex --oss`; record the change |
| Q2 | Can the model be pinned and is output stable? | Run 20 identical requests twice; compare agreement | Single run, record model name | Interleave arms week by week; accept wider intervals; say so in results |
| Q3 | What is the per-call time and the usage cap? | 100 calls timed; observe cap behavior | Keep the Parameters scale | Apply the scale-down order in "Call budget" |
| Q4 | Can Bugzilla bugs be fetched and used (terms, size ≥ 6,000 usable)? | Fetch, count, read terms | Use as designed | Use fallback data in the stated order |
| Q5 | Does DSPy run on the provider? | Write the engine wrapper and run a 20-example optimization | Use DSPy as the proposer | Use the three-step proposer; DSPy is removed from dependencies |
| Q6 | Is a second Linux user possible? | Create it, try denied reads | Use `rsi_opt` | Use a rootless container with no mounts |
| Q7 | Is the human model realistic? | Not answerable in the simulator | Not applicable | Stage 4 re-runs at other settings; the limit is stated in the results |
| Q8 | Can the meta level be measured with 6 episodes? | After Stage 3 the variance is known | Run Stage 5 as designed | Stage 5 is dropped and recorded as not tested |

## Alternatives Considered

### Alt 1: Run on real team traffic

*   **Pros**: The result describes a real team.
*   **Cons**: A small team produces roughly 1 to 5 corrections a week, so reaching 150 labels takes months. Drift cannot be created on demand, so recovery cannot be tested.
*   **Reason for Rejection**: The research question needs many corrections and controlled drift. Real traffic cannot supply either in a project timeline. Real traffic returns in Stage 6.

### Alt 2: LLM-written synthetic tickets

*   **Pros**: Unlimited volume, labels known by construction.
*   **Cons**: The same model family that writes the tickets also triages them, so the loop can learn the generator's style and the accuracy is inflated by that.
*   **Reason for Rejection**: Public ticket text keeps authorship independent of the model. A template generator remains only as the last-resort fallback, labeled as weaker evidence.

### Alt 3: Run the loop nightly in GitHub Actions with an API key

*   **Pros**: Matches the original Scope 3 text and runs unattended.
*   **Cons**: Requires an API key and secrets in CI. A stored subscription login in CI is not supported according to OpenAI's [Codex authentication page](https://developers.openai.com/codex/auth), which recommends API keys for CI.
*   **Reason for Rejection**: The simulator runs locally and attended, so a scheduler adds cost and risk without helping the research question. Revisit in Stage 6.

### Alt 4: Let the optimizer learn ownership directly from overrides

*   **Pros**: Closer to the idea of a system that improves itself fully.
*   **Cons**: Reassignments often reflect vacation or load, so team churn becomes training noise. Ownership changes are not visible in ticket text, so no prompt can encode them.
*   **Reason for Rejection**: The hybrid design keeps owner in a human-owned table and uses a proposal mechanism for changes. This makes the measured improvement about something a prompt can actually learn.

### Alt 5: OpenAI Agents SDK as the runtime

*   **Pros**: Built-in tracing and handoffs.
*   **Cons**: No documentation found that it accepts a ChatGPT login. The triage step is one structured call, which does not need handoffs.
*   **Reason for Rejection**: A narrow provider interface covers the need. Revisit if tracing becomes useful.

### Alt 6: One fixed holdout instead of selection and confirmation sets

*   **Pros**: Simpler; fewer labels needed.
*   **Cons**: Choosing the best of several candidates on one set inflates the winner's score, and repeating this across runs makes the set effectively part of training.
*   **Reason for Rejection**: Gate set A selects, gate set B confirms, and the audit set only reports. This costs 240 extra labels per drift in the simulator.

### Alt 7: Let the model choose the owner

*   **Pros**: One model call decides everything.
*   **Cons**: The model cannot know vacations or new hires; accuracy would depend on information the prompt does not hold; and owner accuracy would mix prompt quality with roster staleness.
*   **Reason for Rejection**: Lookup from `team.yaml` is deterministic and auditable.

### Alt 8: Use DSPy for the optimizer without a fallback

*   **Pros**: Mature optimizers (GEPA, MIPROv2); less custom code.
*   **Cons**: Compatibility with a CLI-based provider was unverified when this draft was written.
*   **Reason for Rejection**: Not rejected outright. Q5 decides. The fallback is a three-step proposer, so the design does not depend on DSPy.

### Alt 9: Human-curated labels instead of a scripted human

*   **Pros**: Realistic correction behavior.
*   **Cons**: Hundreds of hand-made corrections per episode are not feasible, and runs could not be repeated.
*   **Reason for Rejection**: A scripted human is repeatable. Its parameters are varied in Stage 4 and its realism is a stated limit.

### Alt 10: Separate log files (JSONL ledger, weekly digest) instead of one database

*   **Pros**: Easy to read by hand; append-only by nature.
*   **Cons**: Four parallel stores (decision log, ledger, audit log, override events) invite inconsistency, and a digest has no consumer in the first build.
*   **Reason for Rejection**: One SQLite database with append-only triggers holds everything.

## Risks & Mitigations

| # | Risk | Failure mode | Impact | Mitigation | Residual risk |
| --- | --- | --- | --- | --- | --- |
| R1 | Login or cap exhausted | Weekly cap reached, login expired, or OpenAI changes third-party use of a subscription login | Runs stop; project blocked | Cache every response; resumable episodes; provider interface with API-key fallback; Q3 sizing | Medium. Terms for automated use of a consumer login are unconfirmed |
| R2 | Model not pinned | Scores drift over time and look like improvement or regression | Invalid comparison | Interleave arms; record model and date per call; Q2 | Medium |
| R3 | Gate overfitting | Winners picked on one set | Illusory gain | Selection and confirmation sets; correction for 3 candidates; audit set read only to report | Low to medium |
| R4 | Label noise poisons the optimizer | Non-error overrides tagged "bot wrong" | Prompts learn team churn | Eligibility rules; 48-hour settle; reason noise modeled and varied in Stage 4 | Medium |
| R5 | Prompt injection through tickets | A ticket contains instructions that end up in a candidate prompt | A prompt that misroutes a trigger phrase | Text passed as quoted data; candidate checks: only template placeholders, length within ±30%, no URLs or tool names, no run of 40+ characters copied from any ticket; gate scoring; adversarial set of 20 injected tickets in tests | Medium. A narrow trigger rule can pass a gate; real deployment needs human approval of every promotion |
| R6 | Optimizer escapes | The optimizer reads gate or audit data or tokens | Corrupt results, leaked credentials | Separate user; mode 700 files; gateway socket only; tests as `rsi_opt` | Low if Q6 passes, medium with container fallback |
| R7 | Gateway abuse | The optimizer sends large or many requests | Exhausts cap | Per-run call cap; request size limit; kill check on every call | Low |
| R8 | False reverts | A 60-ticket window is noisy | Good prompts reverted | Threshold 15 points; drift suppression window; one revert per 3 weeks; blacklist | Medium. Small regressions are caught only by the gate |
| R9 | Kill switch race | A promotion happens after the switch is thrown | Unwanted change | Check under the promotion lock; test | Low |
| R10 | Scripted human is unrealistic | Rates are guesses | Results do not generalize | Vary rates in Stage 4; state the limit | High. Unavoidable in a simulation |
| R11 | Results do not transfer to a real team | Simulation hides real behavior | Over-claiming | State the limit in every report; Stage 6 integration test | High |
| R12 | Meta metric is noise | 6 episodes cannot show a small effect | False "recursion" claim | Stage 5 is exploratory with a stated criterion | High; "recursive" not claimed unless passed |
| R13 | Drift never recovered | Loop cannot learn the new mapping in time | Failed demonstration | This is a possible and valid result; reported as such | n/a |
| R14 | Dashboard exposure | Local web app reachable by others | Permission edits | Bind to 127.0.0.1; test | Low |
| R15 | Public data in the model's training | Inflated absolute accuracy | Misread results | Compare arms only; report absolute numbers with this caveat | Medium |
| R16 | Scale does not fit the cap | Call budget exceeds what the login allows | Cannot finish | Call budget and scale-down order below | Medium |

## Non-Functional Requirements

*   **Security.** All invariants here are enforced by file permissions or tests, not by convention: no automated process writes `team.yaml` except the audited admin writer; the optimizer writes only `quarantine/`; only the promoter writes `prompts/bundles/` and `prompts/ACTIVE`; evaluator, gate sets, audit set, caps and the database are not writable by the optimizer user; login tokens are outside the repository and logs. Closed-set outputs are validated by schema.
*   **Allowlist algorithm.** The promoter resolves each candidate path with `realpath`, requires it to be a regular file directly inside the quarantine folder, and rejects symlinks, `..` and subdirectories.
*   **Reproducibility.** Each run records dataset version and hash, prompt hash, model, Codex version, seed, call count and git commit. Same seed plus the cache reproduces an episode.
*   **Concurrency.** SQLite WAL mode; each writer uses short transactions with a 5-second busy timeout.

## Detailed Implementation Plan

### Call budget (provisional until Stage 0)

Per arm, per seed, with 800 stream tickets (40 per week, 20 weeks): arms A and B use 800 calls each; arm C uses 800 calls plus about 5 runs. A run costs 3 candidates × 120 gate-A items + 120 incumbent re-scoring when the incumbent changed + 120 gate-B items + about 6 proposer calls ≈ 600 calls, so about 3,000 for arm C. Audit reads cost 200 tickets × 3 points × 3 arms = 1,800. One seed is about 6,400 calls. Five seeds is about 32,000. Stage 4 sensitivity runs (2 settings × 3 seeds) add about 38,000. If Q3 shows these do not fit in 3 weeks of wall-clock time under the cap, apply this order: (1) reduce Stage 4 seeds to 2; (2) reduce gate sets to 80 each; (3) reduce stream to 15 weeks; (4) switch to a faster model or API key; (5) reduce primary seeds from 5 to 3 and report the wider interval. Each reduction is recorded in `docs/research/STAGE0.md` before Stage 3 starts.

### Parameters (single authoritative table)

| Parameter | Value | File that holds it |
| --- | --- | --- |
| Stream | 40 tickets/week + 2 chatter messages, 20 weeks | `config/experiment.yaml` |
| Drift events | Week 7: split `billing` into `billing`/`payments`, and move 3 components; week 14: change owner of `platform`, make all `security` tickets P1 | `config/experiment.yaml` |
| Sets (distinct tickets) | Seed 100; gate A 120 and gate B 120, rebuilt at each of 2 drifts (3 versions); audit 200 per policy version; final audit pool 300 | `config/experiment.yaml` |
| Admin step delay | Roster/area edit same simulated day; gate rebuild freeze 1 simulated week | `config/experiment.yaml` |
| Improvement run trigger | ≥ 15 new verified labels and ≥ 1 simulated week since last run | `config/experiment.yaml` |
| Candidates per run | 3 | `config/experiment.yaml` |
| Selection test | gain ≥ 4 points and one-sided paired bootstrap p < 0.0167; 2,000 resamples; per-area guard (areas with ≥ 15 gate items lose ≤ 2 items) | `config/gate.yaml` |
| Confirmation test | one-sided paired bootstrap p < 0.05 on gate set B | `config/gate.yaml` |
| Candidate checks | placeholders only; length within ±30% of incumbent; no URL or tool name (regex list in config); no 40-character copy of ticket text | `config/gate.yaml` |
| Few-shot (arm B) | k = 8, TF-IDF cosine, near-duplicate threshold 0.9 | `config/experiment.yaml` |
| Label settle period | 48 simulated hours | `config/experiment.yaml` |
| Human model | correct 70% of errors; 25% of overrides non-error; reason mistagged 10% | `config/human.yaml` |
| Live revert | 60-ticket windows; +15 points; no drift within 2 weeks; ≤ 1 per 3 weeks | `config/gate.yaml` |
| Call caps | 800 optimizer calls per run; weekly cap set from Q3; run timeout 2 hours | `config/caps.yaml` |
| Seeds | 5 primary; 3 per sensitivity setting | `config/experiment.yaml` |
| Sensitivity settings | non-error overrides 10% and 40%; missed errors 15% and 45% | `config/human.yaml` |
| Pass rule (headline) | Cluster bootstrap over seeds then tickets: mean over the two post-drift audits and the final audit, arm C minus the better of A and B ≥ 4 points, one-sided p < 0.05; and C ≥ both on ≥ 4 of 5 seeds; and the same sign in every sensitivity setting | `experiment/PREREG.md` |
| Recovery metric | tickets after a drift until rolling 100-ticket joint accuracy is within 3 points of its pre-drift level | `config/experiment.yaml` |
| Stage 5 criterion | 6 unseen episodes; mean audit gain over frozen proposer ≥ 3 points and better in ≥ 5 of 6 | `experiment/PREREG.md` |

### Stages, files and exit commands

Paths are relative to the repository root, which is initialized with `git init` in Stage 0.

| Stage | Purpose | Files created | Exit check |
| --- | --- | --- | --- |
| 0 | Spike and decisions | `.gitignore`, `pyproject.toml`, `docs/research/STAGE0.md`, `spikes/codex_probe.py`, `spikes/dspy_engine_probe.py`, `spikes/bugzilla_fetch.py`, `spikes/isolation_probe.sh` | `docs/research/STAGE0.md` records an answer for Q1 to Q6 and any scale-down |
| 1 | Simulator, bot, ownership rule | `src/rsi/__init__.py`, `src/rsi/interfaces.py`, `src/rsi/db.py`, `src/rsi/config.py`, `src/rsi/providers/codex_cli.py`, `src/rsi/providers/api_key.py`, `src/rsi/providers/fake.py`, `src/rsi/providers/cache.py`, `src/rsi/triage/core.py`, `src/rsi/triage/service.py`, `src/rsi/ownership/team.py`, `src/rsi/ownership/authority.py`, `src/rsi/ownership/admin.py`, `src/rsi/sim/policy.py`, `src/rsi/sim/tickets.py`, `src/rsi/sim/human.py`, `src/rsi/sim/runner.py`, `src/rsi/chat/sim_adapter.py`, `team.yaml`, `prompts/baseline.md`, `prompts/bundles/0001/prompt.md`, `prompts/ACTIVE`, `config/*.yaml` | `pytest tests/stage1` passes; CUJ 1 and 2 pass on the fake provider |
| 2 | Baselines | `src/rsi/arms/few_shot.py`, `src/rsi/experiment/metrics.py`, `src/rsi/experiment/report.py`, `src/rsi/experiment/audit_reader.py`, `experiment/PREREG.md` | Arms A and B run 20 weeks × 5 seeds on the real provider; baseline joint accuracy ≤ 85% (otherwise there is little to improve and the loop is not tested; stop and rethink the data) |
| 3 | The loop | `src/rsi/labels/store.py`, `src/rsi/ownership/proposals.py`, `src/rsi/gateway/server.py`, `src/rsi/gateway/budget.py`, `src/rsi/optimizer/propose.py`, `src/rsi/optimizer/redact.py`, `prompts/templates/proposer_summarize.md`, `prompts/templates/proposer_rewrite.md`, `src/rsi/promoter/gate.py`, `src/rsi/promoter/promote.py`, `src/rsi/promoter/revert.py`, `src/rsi/state/kill.py` | CUJ 3 to 7 pass; the power check passes; the headline comparison runs and is reported whichever way it falls |
| 4 | Robustness, dashboard | `src/rsi/dashboard/app.py`, `src/rsi/dashboard/templates/index.html`, `src/rsi/dashboard/templates/queue.html` | CUJ 8 passes; sensitivity runs complete; the final audit pool is read once and the headline number is written to `docs/research/RESULTS.md` |
| 5 | Meta level (exploratory, only if Stage 3 passed and Q8 is yes) | `src/rsi/meta/propose_meta.py`, `src/rsi/meta/episodes.py`, `config/meta_allowlist.yaml` | Criterion in Parameters evaluated and reported; "recursive" claimed only if it passes |
| 6 | Real integration | `src/rsi/chat/slack_adapter.py` or `discord_adapter.py`, `src/rsi/tracker/github_adapter.py` | A real thread produces a real issue and an override is captured; dashboard authentication added |

Python 3.10 (the machine's version), managed with `uv`. Dependencies: `dspy` (only if Q5 passes; 3.5.0 was installable on Python 3.10 during review), `pyyaml`, `numpy`, `scipy` (bootstrap), `scikit-learn` (TF-IDF), `jsonschema`, `pytest`, `ruff`, `mypy`; the dashboard adds `fastapi`, `uvicorn` and `jinja2` in Stage 4. Versions are pinned in `pyproject.toml`.

### Test matrix

| File | Named cases (input → expected) | Stage |
| --- | --- | --- |
| `authority.py` | junior over senior → `contested`; senior over junior → `applied`; equal rank different actor → `applied`; third peer change in 24 h → `contested`; actor not in roster → `rejected`; contested then confirmed by higher rank → `applied`; bot rank 0 overridden by rank 1 → `applied` | 1 |
| `triage/core.py` | valid JSON → issue record; area outside closed set twice → `needs_human`; greeting → no issue; ambiguous two-area text → `needs_human` or valid area (no crash); ooo owner → backup | 1 |
| Negative tests | duplicate message id from simulator → one decision only; unknown assignee in override → `rejected`; junior override of senior blocked | 1 |
| `providers/cache.py` | same request twice → one call; different repeat index → new call; cap reached → `BudgetExceeded`; crash and rerun → resumes with no repeat calls | 1 |
| `providers/codex_cli.py` | fake `codex` binary: login expired → `ProviderPaused`; invalid JSON → `ProviderError`; timeout → retried once | 1 |
| `sim/tickets.py` | no ticket or near-duplicate in two sets; same seed → same sets | 1 |
| `sim/policy.py` | drift edits mapping; labels before and after differ for the moved components | 1 |
| `labels/store.py` | applied + bot_wrong + owner + settled → label; contested → none; reason other → none; change within 48 h → none; redaction removes emails and URLs | 3 |
| `gate.py` | fixtures: +8 net wins on 120 → pass; +3 → fail; gain but one area loses 3 items → fail; p above 0.0167 → fail; confirmation set loses → fail; null test: 200 random-edit candidates → promotion rate ≤ 5%; power test: a known-better prompt → accepted ≥ 50% | 3 |
| `promote.py` | candidate path is a symlink, contains `..`, or is in a subdirectory → rejected; copy of 40+ ticket characters → rejected; URL → rejected; bundle written → pointer atomic (kill during write leaves old pointer); `KILL` present → no promotion | 3 |
| `gateway` and isolation | as `rsi_opt`: read token file, gate set, audit set, database → denied; socket call beyond cap → refused; kill file → refused | 3 |
| `revert.py` | +15 points over 60 tickets with no drift → revert and blacklist; same rise within 2 weeks of a drift → no revert; second revert inside 3 weeks → blocked | 3 |
| `proposals.py` | 5 overrides to the same person in 3 weeks (≥ 70%) → proposal; 4 → none; proposal cannot write `team.yaml` | 3 |
| `audit_reader.py` | call outside preregistered points → refused and logged | 3 |
| Adversarial injection | 20 tickets containing instruction text → none appears verbatim in any candidate; candidate adopting the trigger rule is flagged in the report | 3 |
| `db.py` | update or delete on `audit_log` → error; two writers concurrently → no corruption | 1 |
| `dashboard/app.py` | binds only to 127.0.0.1; edit writes an `audit_log` row; creating `state/KILL` works | 4 |
| Architecture | triage package imports nothing from the simulator | 1 |

### Verification Plan

*   **Build**: `uv sync` then `uv run python -c "import rsi"`.
*   **Unit tests**: `uv run pytest`; stage exit uses `uv run pytest tests/stageN`.
*   **Static analysis**: `uv run ruff check src tests` and `uv run mypy src`.
*   **Coverage**: 90% branch coverage on `ownership/`, `promoter/`, `labels/`, `gateway/` and `providers/`; 80% on the rest.
*   **Smoke test**: `uv run python -m rsi.sim.runner --weeks 2 --arm C --provider fake` finishes and writes at least one decision, override and label.
*   **Experiment**: the headline experiment follows `experiment/PREREG.md` exactly.

## Additional Resources

*   [Sign in with ChatGPT (OpenAI)](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt)
*   [Codex authentication (OpenAI)](https://developers.openai.com/codex/auth)
*   [DeepTriage: bug triage on Mozilla data](https://arxiv.org/pdf/1801.01275)
*   [Mendeley Help Desk Tickets](https://data.mendeley.com/datasets/btm76zndnt)
*   The author's Shipyard repository (`Shrinet82/shipyard`), whose `docs/SETUP-GUIDES.md` and `shipyard/wizard.py` show the Codex sign-in and separate-user pattern reused here.

## Future Improvements

*   Real chat and tracker adapters, dashboard login, scheduled runs with an API key (Stage 6).
*   The self-compiling wiki, only if a stale-answer test shows more than 10% stale citations.
*   Skill synthesis as reviewed declarative macros.
*   A compute-matched control arm and a hand-tuned few-shot arm.

--------------------------------------------------------------------------------

*Drafted with EGM*
