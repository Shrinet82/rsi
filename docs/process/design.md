# A Gated Self-Improvement Loop for a Ticket-Triage Bot, Tested in a Simulator

*   **Author:** Shashwat Pratap Singh
*   **Status:** Draft 4 (design only; build detail is in `implementation_plan.md`)
*   **Date:** 2026-12-11
*   **Approvers:** Shashwat Pratap Singh (author and sole approver; chosen because this is a single-author research build with no production data)

## Overview

This document designs a bot that sorts incoming team tickets and improves its own sorting prompt from the corrections people make, and an experiment that tests whether that improvement is real. The project is code-named "RSI" (recursive self-improvement). **This build is not recursive**: the bot improves its prompt, but nothing improves the improver. Editing the improver's own instructions is deferred (Future Improvements), and the word "recursive" is not used for any result.

The bot reads a chat message that describes a problem and decides the **area** (for example `sync`) and the **priority** (`P1`, `P2`, `P3`). The **owner** comes from a lookup table. When a person corrects the bot, the correction is stored. After enough trustworthy corrections, an optimizer proposes new prompts, and a promoter makes one active only if it beats the old one on tickets the optimizer never saw.

The first build runs only in a **simulator**: public Mozilla Firefox bug reports stand in for tickets, a hidden policy defines the correct answers, and a scripted human corrects the bot. There is no real chat platform, tracker or hosting.

The companion `implementation_plan.md` holds the schema, parameters, data specification, prompt and call contracts, call budget, exact file lists and tests. **Numbers repeated in this document are for readability; the plan's Parameters table is authoritative.** The exception is the **verdict parameters** (`weeks` 16, `drift_week` 8, `audit_size` 150, `seeds_primary` 5, `min_seeds` 4, `pass_mean_gain` 4 points, `pass_alpha` 0.05, `pass_seed_fraction` 0.8, `bootstrap_resamples` 10,000, `bootstrap_seed` 20261211, and the SHA-256 of `prompts/baseline.md`): `config/prereg.yaml` is their single owner, this document restates the same list, and the whole repository is frozen at the git tag `prereg-v1` before the headline run.

### Terms

| Term | Meaning |
| --- | --- |
| Message | One chat message posted by the simulator. A *ticket* is a message built from a real bug report; *chatter* is a hand-written non-ticket line (greeting, thanks). The bot is not told which is which. |
| Stream | The ordered sequence of messages an episode posts, week by week. |
| Simulator | The program that posts the stream, holds the correct answers and plays the humans who correct the bot. |
| Hidden policy | A versioned table mapping a ticket's Bugzilla component and severity to the correct area and priority. Only the simulator and the scoring code read it. |
| Policy version | The number in `team.yaml` (`version`). It is the single source of truth for the version in force, and changes only when the admin writer replaces `team.yaml`. |
| Drift | The one scheduled policy change: an area splits into two, so the correct area changes for some tickets. |
| Roster, rank | The people in `team.yaml` and their seniority: 0 bot, 1 junior, 2 mid, 3 senior, 4 lead. |
| Issue record | The bot's reply for a message it judges to be a ticket: area, priority, owner. |
| Setter | The actor (bot or person) whose assignment of a ticket is currently in force. |
| Episode | One replay of one arm for one seed over the whole stream. |
| Improvement run | One pass of optimizer plus promoter inside an episode. |
| Incumbent | The prompt currently active. A *candidate* is a proposed replacement. |
| Prompt bundle | A numbered folder holding one prompt version and its metadata. |
| Quarantine | The folder where the optimizer leaves candidates; only the promoter reads it. |
| Arm A | Control: the fixed hand-written `baseline` prompt, never changed. |
| Arm B | Control: `baseline` plus the most similar current corrected tickets in each request. No optimizer. |
| Arm C | Treatment: arm B's retrieved examples plus the loop, which rewrites the instruction text. (Amended 2026-12-12 after the Stage 3 pilot: the original arm C had no examples and never beat the baseline, while examples alone did; see `docs/research/PILOTS.md`.) |
| Arm D | Reference, no language model: a TF-IDF and logistic-regression classifier trained on the corrections that its own mistakes produce. Reported, not in the pass rule. |
| Gate set A / gate set B | Labeled tickets used by the promoter. A ranks candidates (one per policy version); B confirms the winner (a fresh draw per improvement run). |
| Audit set | Labeled tickets read only to report results, once per arm and seed at a scheduled time. |
| Optimizer / Promoter | The module that writes candidate prompts (text in, text out) and the module that tests candidates and moves the active-prompt pointer. |
| Admin writer | The only code allowed to write `team.yaml`. Every write is logged. |
| Kill file | The file `runs/KILL`; if it exists, optimizer calls and promotions are refused. |
| Stage / Scope / Phase 1 | A *Stage* is a build step (0 to 4) in the plan. *Scope 1 to 4* are the original product ideas (triage bot, wiki, gated loop, skill synthesis and self-editing optimizer); this build covers Scope 1 and Scope 3. *Phase 1* means this build. |

### Decisions carried in from earlier work

1.  The goal is to **demonstrate** that a gated self-improvement loop works, not to ship a team product first.
2.  Data comes from a simulator built on public ticket text. Real chat and tracker integration come after the loop works.
3.  The model is reached through **AWS Bedrock** using the author's existing AWS credentials (decided 2026-12-12): documented, paid per token, temperature settable, about 10 calls per second measured. Classification uses a small model (Amazon Nova Lite) and the optimizer's rewriting steps a larger one (Mistral Large 3); both are named in the plan and recorded per call. Two ChatGPT-login paths were also measured on 2026-12-11 (`docs/research/STAGE0_codex_findings.md`): the official `codex exec` command-line tool (slow) and the Codex backend inside the DSPy library (fast, but a third-party use of the login token whose terms are unconfirmed). All paths sit behind one provider interface; Stage 1 builds the Bedrock provider plus a fake one, and either Codex path is added only by plan amendment.
4.  Ownership is hybrid: a human-owned `team.yaml` plus a seniority rule for overrides. The permissions dashboard is a separate module, built after the loop.

## Motivation and Problem Statement

A small team that routes tickets by hand loses time to misrouted tickets, and each correction is knowledge that is thrown away. The author wants corrections to improve the bot automatically, without the bot being able to damage itself or the team's setup.

**Research question.** On a simulated team whose rules change once during the run, does a prompt rewritten from verified corrections and promoted through a statistical gate classify tickets more accurately than (A) a frozen prompt and (B) a frozen prompt with retrieved corrected examples? Arm C keeps B's retrieved examples, so the comparison with B isolates what rewriting the instructions adds on top of examples.

**Success** is defined once, in the Pass Rule, and frozen in `config/prereg.yaml`. A finding that B matches C is valid and useful: it means the optimizer is not worth its cost.

**Why this is hard.**

1.  **Few labels.** A real team produces tens of corrections in months; the simulator produces about 7 a week. Results come from a simulation and say so.
2.  **A rising score can be an illusion.** A candidate chosen because it scores highest on one set rises through selection, not learning. The gate ranks on one set and confirms on a fresh set.
3.  **Untrusted text reaches a program that edits prompts.** The optimizer reads ticket excerpts. The design limits what it can write and states the risk that remains.
4.  **A noisy model.** Even at temperature 0, repeating a request can change the answer (0 of 80 repeats changed on Nova Lite and Mistral Large 3, 4 of 80 on Qwen3-32B; the ChatGPT paths changed 5 to 8%, where temperature cannot be set). The design pins the model and temperature, caches responses, and runs arms interleaved.

## Goals

*   **G1.** Build the triage bot behind a narrow chat interface. Every decision records its prompt version and policy version.
*   **G2.** Build the hybrid ownership core: `team.yaml`, the admin writer, and the seniority rule deciding whether an override is applied, contested or rejected. Proposals and the dashboard are deferred.
*   **G3 (hypothesis).** Run the Pass Rule honestly on arms A, B and C. If it fails, report a failure.
*   **G4.** Build the safety structure into the loop: optimizer text-only output, promoter as the only writer of the active-prompt pointer, candidate checks, fresh-set confirmation, call caps and a kill file. OS-level separation of the optimizer is deferred until real credentials or tickets exist.
*   **G5.** Keep chat and ticket boundaries narrow so real adapters can replace the simulator. One test checks that the triage package imports nothing from the simulator.

## Non-Goals

Real chat or tracker integration, scheduled cloud runs, the self-compiling wiki, skill synthesis, any claim that results transfer to a real team, and everything in Future Improvements.

## Critical User Journeys

Numbers are named parameters; values are in the plan.

### CUJ 1: Triage a message

*   **Given**: the simulator posts a message; `team.yaml` and the active prompt bundle are loaded.
*   **When**: the bot receives it.
*   **Then**: the bot stores the message text and a decision for **every** message (ticket or chatter): `is_ticket`, area, priority, owner, prompt version and policy version. A reply (issue record) is sent only when `is_ticket` is true. If the model's answer is invalid or the provider fails after one retry, the decision is stored with `needs_human = true`, `is_ticket` and area unset; this flag is set by code, never by the model. A real ticket the model calls a non-ticket, or a `needs_human` ticket, is scored wrong; a chatter message is a false positive only when the bot creates an issue for it.

### CUJ 2: Human override with seniority

*   **Given**: a decision has a current assignment and a setter (initially the bot, rank 0).
*   **When**: a person overrides area, priority or owner.
*   **Then**: the seniority table gives `applied`, `contested` or `rejected`, stored with actor, rank and reason. A contested override waits for resolution and expires after `contest_expiry_days`.

### CUJ 3: Improvement run

*   **Given**: at least `trigger_min_labels` current (non-stale) labels not yet consumed by a completed run, at least `trigger_min_gap_weeks` since the start of the last attempt, fewer than `max_runs_per_episode` attempts (every attempt counts, whatever its outcome, except one interrupted by a provider pause or crash, which is simply run again), a day inside the `weeks` weeks (no runs on flush days), and no kill file.
*   **When**: the runner's end-of-day step starts a run.
*   **Then**: the optimizer writes 3 candidates to quarantine. The promoter checks them, ranks the survivors on gate set A, confirms the best on a fresh gate set B, and moves the pointer only if it passes. Every outcome (promoted, rejected, halted, failed) is stored as a `promotions` row.

### CUJ 4: Drift

*   **Given**: the Monday of week `drift_week` arrives.
*   **When**: the runner applies the drift, before any message of that day.
*   **Then**: the admin writer replaces `team.yaml` with the version-2 file (new area list, version bump, audit-logged); the hidden policy for messages posted from then on is version 2; gate set A for version 2 and the post-drift audit set apply from then on. Labels whose final area is no longer in the area list are stale and are no longer used by arms B, C and D; other labels stay valid. Every arm, including frozen arm A, receives the new area names and descriptions through `team.yaml`, so what the post-drift comparison measures is learning beyond what the area list gives. Arm C's learned prompt text is kept, and may still name a retired area; the candidate checks (below) make that fixable, and the effect is reported, not hidden.

### CUJ 5: Kill file

*   **Given**: an improvement run is in progress.
*   **When**: `runs/KILL` exists.
*   **Then**: the next optimizer call, the next gate-scoring batch and the pointer move are each refused; the run ends `halted`. Triage and audits continue. The file covers every episode.

## Architecture

### Components and trust boundaries

Phase 1 uses process structure, not operating-system users. The weaker guarantee is stated: code running as the main user can read what the main user can read. This is acceptable only because the simulation holds no real data, and the optimizer module receives text and a provider handle, never the credentials. OS-level separation is the first item of Future Improvements and becomes mandatory before real data is used.

| Component | Reads | Writes |
| --- | --- | --- |
| Simulator and runner | everything | stream `scores` (through the shared scoring module), `episodes` status and position, `improvement_runs`, `label_uses`, the run's `inputs/` folder; `promotions` rows for runs that end before the promoter |
| Triage service | `team.yaml`, active prompt, `labels` and `messages` (arm B examples), provider | `messages` (what it received), `decisions`, `assignments` |
| Provider (with cache and budget) | AWS credentials profile (never the repository) | `calls` (shared per-seed file), `episodes` counters, `audit_log` (provider errors) |
| Authority checker | `assignments`, `overrides`, `team.yaml` | `overrides`, `override_resolutions`, `assignments` |
| Label deriver | `decisions`, `overrides`, `override_resolutions`, `assignments`, `team.yaml` | `labels` |
| Optimizer input builder (`ownership/optimizer_input.py`, called by the runner) | `labels`, `decisions`, `messages` | the optimizer input file |
| Optimizer | active editable text, proposer templates, area names, optimizer input file (arguments), a provider handle | quarantine only |
| Promoter | quarantine, gate sets, policy, `team.yaml`, `messages` text of the run's input labels | `prompts/bundles/`, `prompts/ACTIVE`, `promotions`, gate `scores`, `audit_log` (bundle creation) |
| Audit reader | audit set, policy | audit `scores`, `audit_log`, the audit ledger |
| Admin writer | `team.yaml` | `team.yaml`, `audit_log` |

```mermaid
flowchart LR
  SIM[Simulator + runner] -->|messages| TRI[Triage service]
  TEAM[(team.yaml)] --> TRI
  ACT[(prompts/ACTIVE)] --> TRI
  TRI -->|calls| PROV[Provider + cache + budget]
  TRI --> DB[(rsi.db per arm and seed)]
  PROV --> CDB[(calls_seed.db shared by arms)]
  SIM -->|override events| AUTH[Authority checker]
  AUTH --> DB
  SIM -->|drift| ADM[Admin writer]
  ADM --> TEAM
  DB --> LBL[Label deriver]
  LBL --> INB[Optimizer input builder]
  INB --> INP[Optimizer input file]
  INP --> OPT[Optimizer]
  OPT -->|model calls, capped| PROV
  OPT -->|candidates| Q[(quarantine/run/)]
  Q --> PRO[Promoter]
  GATE[(gate sets)] --> PRO
  PRO -->|scores via| PROV
  PRO -->|moves pointer| ACT
  PRO --> DB
  RUN[Runner] -->|scheduled points only| AUD[Audit reader]
  AUD --> DB
  KILL[runs/KILL] --> OPT
  KILL --> PRO
```

### What the loop can and cannot fix

The model decides **area and priority** from the message and the closed lists. The **owner** is a lookup in `team.yaml`. The optimizer can change only the instruction text of the prompt. The drift here (an area splits) changes the correct area for some tickets. The new area names and short descriptions reach every arm through `team.yaml`; which of the old area's components belong to which new area is learnable only from corrections or from the descriptions' two example components. Ownership drift is out of this build. The area list is filled into the prompt from `team.yaml` at run time, so adding an area is an admin step, never an optimizer edit.

### Ground truth, labels and metrics

*   **Ticket source.** Mozilla Bugzilla, product Firefox, resolved FIXED, fetched per component through the public REST API (reachable without a key on 2026-12-11; terms of use still to be read). Ticket text is the title plus first comment, redacted and shortened. Fields kept: component and severity.
*   **Hidden policy.** Version 1 maps each listed component to one of about 8 areas named after real component groups, and Bugzilla severity to `P1`, `P2`, `P3`. Version 2 splits `ui-chrome` into `tabs-toolbars` and `theme-menus`. Correct answers are real human-attached labels regrouped by a rule, so they are learnable from wording. The prompt describes each area as "Issues like" followed by up to two of its components; single-component areas are therefore partly given away, and the learnable part is the multi-component areas and the priority. The mapping files are frozen at the end of Stage 0 (plan: Simulator data).
*   **Measured learnability (required).** Stage 0 measured the majority-class floor, a TF-IDF plus logistic-regression ceiling on joint accuracy, and the baseline prompt's accuracy on 150 policy-labeled tickets (Q6); the Stage 2 pilot re-checks the baseline on the pre-drift weeks of a development stream. The experiment proceeds only if the thresholds in Open Questions hold. Stage 0 also reported the priority marginal; the first mapping made 94% of tickets P3 (a prompt could gain just by learning the prior), so the mapping was rebalanced to P2 49%, P3 45%, P1 6%.
*   **Joint accuracy (primary metric).** A message that is a ticket is correct if area and priority both equal the policy's answer at the time it was posted. `needs_human`, and a ticket the bot calls a non-ticket, count as wrong. Chatter is scored separately as a false-positive rate. Owner accuracy (stream rows only) is reported, not claimed; owner truth is the area's owner in the `team.yaml` of the message's posting version.
*   **Stored scores.** Every score used in a report or in the Pass Rule is a stored row in the `scores` table (kind: stream, audit, gate A, gate B), written by the component that computed it. Reports read only these rows.
*   **Label sources.** Gate and audit sets are labeled from the policy directly, standing in for team labeling; the cost of rebuilding gate set A at the drift is the number of tickets labeled (reported). Learning labels come only from simulated corrections, so they carry that model's noise. Labels are not retracted: a later change after a label exists leaves the label in place (accepted noise).
*   **Scripted human.** All draws are keyed by (seed, message id, purpose), so every arm sees the same human randomness for the same message. For a ticket the bot got wrong, a correction happens with probability `p_correct` after a delay of 1 to 48 simulated hours; the actor is the true area's owner, another person of rank 2 or higher, or the junior, with fixed shares; the override sets whichever of area and priority are wrong, reason `bot_wrong`. For a ticket the bot got right, a non-error reassignment happens with probability `p_reassign`: a person from another area moves it to their area, reason `person_unavailable` or `load`, wrongly tagged `bot_wrong` with probability `p_mistag`. With probability `p_second` a correction is followed 2 to 5 days later by a second override (reason `context_changed`) from a different person, which exercises the peer and junior-over-senior cases; an unresolved contested override is confirmed, 1 to 3 days after it was made, by a person ranked above the setter at that time with probability `p_confirm`, otherwise it expires. The ownership core affects the verdict only through label eligibility; the contested and peer paths fire rarely (about one override a week) and are covered mainly by unit tests. Because non-error moves depend on how often the bot is right, their share of all overrides is an outcome (about 20% at 55% accuracy), not a fixed rate. Rates are guesses; the limit is stated in results.
*   **Metrics reported.** Joint accuracy per arm on each audit set and on the stream; per-area accuracy; chatter false-positive rate; owner accuracy; logical requests and real calls per arm; label yield; run outcomes; recovery time (below).

### Seniority rule

`assignments` keeps, per decision, the current area, priority, owner, setter and setter's rank (initially the bot, 0). Rules apply in order to each override:

| # | Case | Outcome |
| --- | --- | --- |
| 1 | Actor not in the roster | `rejected` |
| 2 | Actor rank > setter's rank | `applied` |
| 3 | Actor is the current setter | `applied` |
| 4 | Actor rank = setter's rank (a peer) | `applied`, unless the ticket already has `peer_change_limit` applied overrides, by any actor, in the `peer_change_window_hours` ending at this override's time, then `contested` |
| 5 | Actor rank < setter's rank | `contested` |

**State transition.** An override that is *effectively applied* (outcome `applied`, or outcome `contested` with a later resolution `applied`) sets whichever of area, priority and owner it names; if it sets an area and not an owner, the owner becomes that area's owner in `team.yaml` at that time (null if the area no longer exists); the override's actor becomes the setter with their own rank. `contested` (before resolution), `rejected`, `denied` and `expired` change nothing.

**Resolution.** A person ranked above the setter at that time, or the setter, may resolve an unresolved contested override `applied` or `denied`; the record is separate and append-only. A resolution `applied` is applied at the resolution time and overwrites the current value of the fields the override names. After `contest_expiry_days` an unresolved one becomes `expired`. A contest against a rank-4 setter can be resolved only by that setter, otherwise it expires. The runner's end-of-day step performs expiry.

**Label eligibility.** A label exists for a message when the last effectively-applied override has reason `bot_wrong`, its actor owns the bot's area or the corrected area (owner in `team.yaml` at that time) or has rank 3 or higher, and `label_settle_hours` have passed since that override took effect (for a resolved contest, since the resolution). `final_area` and `final_priority` are the `assignments` values then. Overrides that are contested and unresolved, rejected, denied or expired never create labels.

### Experiment design

*   **Same inputs.** For each seed, all arms see the same stream, policy, drift and human draws, and differ only in how the prompt is produced. Arms run **interleaved day by day in one process**, so any model change hits all arms together. Each (arm, seed) has its own state root and database.
*   **Sets.** Per seed, all pairwise disjoint and free of near-duplicates: the stream; gate set A for each policy version; a pool from which a fresh gate set B is drawn for every run; a pre-drift audit set and a post-drift audit set. The audit sets of the primary seeds are drawn from one global shuffle and are disjoint across seeds; the other sets may overlap across seeds. There is no seed set; arms B, C and D start with no examples.
*   **Daily order.** Each simulated day: (1) on the drift Monday, the drift is applied first; (2) the day's messages are posted and triaged; (3) due human events (overrides, resolutions) occur; (4) expiries are swept; (5) labels are derived; (6) if the trigger holds, one improvement run happens (it consumes no simulated time); (7) scheduled audits are read at the end of the day. After the last week, two further days are processed so late corrections occur.
*   **Staleness rule.** Arms B, C (through the optimizer input builder) and D use only *current* labels, through one shared function: a label is current if its `final_area` is in the present `team.yaml` area list. After the drift, labels for the retired area are therefore dropped and all others kept. A message's policy version is the one in force when it was posted, and a correction follows that same version. This is the same rule for all three arms, but it means arm C's promoter also uses policy-true labels (gate sets) that B and D never see; the number of such oracle labels consumed per arm is reported beside every C-minus-B and C-minus-D figure.
*   **Model identity.** Every call uses a pinned model name and records it and the provider version. Sampling is not seeded; each distinct request is cached by hash. Arms share one cache file per seed, so an identical request (for example arms A and C before C's first promotion) is answered from storage. Real calls per arm therefore depend on arm order; the reported figure is **logical requests issued** (hits plus misses) per arm, with real calls reported alongside.
*   **Audit access.** Only the audit reader opens audit sets. Each set is read once per arm and seed, as a resumable read: scores are stored as they complete, and only a completed read blocks a later one. A completed read is also appended to an audit ledger outside the episode root, and an episode with a ledger entry cannot be reset. The pre-drift set is read at the end of the day before the drift Monday (report only); the post-drift set at the end of the final day. Any other read is refused and logged. The optimizer never sees audit text, and the promoter and candidate checks never read it.
*   **Compute and controls.** Arm C uses more calls than A or B; no compute-matched control is built. The baseline prompt is drafted from area descriptions only, before any result, then frozen and committed. Arm B uses `fewshot_k` examples without tuning, and arm C uses the same retrieval, so "C beats B" means the rewritten instructions add something to untuned retrieval; arm D shows what a no-LLM learner gets from the same corrections.
*   **Pilots and sensitivity runs.** Development seeds (101 and up) are used for pilots, smoke runs, calibration and the sensitivity run, with their own sets. A development run never reads a primary seed's sets. Primary seeds are 1 to 5, and the runner refuses to run them with any override or from any commit other than the clean tagged one.
*   **Recovery metric (report only).** The pre-drift level is the mean joint accuracy over the last 4 weeks before the drift. Recovery time is the number of stream tickets after the drift until the rolling 60-ticket joint accuracy first reaches that level minus 3 points (the first 59 tickets mix versions; censored at the episode end if never reached). The window is noisy by construction.

### Pass Rule (the single success definition)

Computed once, after all primary episodes finish, on the post-drift audit set (`audit_size` tickets per seed). Each arm is scored with whatever it uses at the audit read, which is at the end of the last simulated day after the final week and the two flush days: A the baseline, B the baseline with retrieval, C its active bundle, D its retrained classifier. No improvement run starts on a flush day. A seed is *complete* when arms A, B and C are `done` and have a completed post-drift audit read; incomplete seeds are listed in the report and excluded from n (a failed seed is never silently dropped). The verdict parameters are listed in the Overview and frozen in `config/prereg.yaml`.

C passes only if **all** hold:

1.  The mean over seeds of (C minus A) joint accuracy and of (C minus B) are each at least `pass_mean_gain` (4 points).
2.  For each of A and B, the one-sided paired bootstrap p over the pooled audit tickets (resampled within seed; function and seed in the plan) is below `pass_alpha` (0.05). Requiring both tests is an intersection, so no multiplicity correction is needed.
3.  C is better than both A and B on at least ⌈`pass_seed_fraction` × n⌉ of the n completed seeds (fraction 0.8).

Planned n is 5. The verdict is `pass`, `fail` or `not_testable`; if n < `min_seeds` (4) it is `not_testable` and the numbers are descriptive only. The report always gives the mean difference with a 95% bootstrap interval for C minus A and for C minus B, conditional on these seeds. Seeds, weeks and audit size change only through the plan's pre-registered scale-down order, before the freeze. The pre-drift audit, recovery metric, arm D and sensitivity runs never change the verdict. The Stage 3 pilot estimates the C-minus-A effect and its spread, and from them the simulated probability that this rule passes; both go into `config/prereg.yaml` before the freeze. If that probability is under 30%, the author is told before the experiment is run: the experiment may be underpowered, and a `fail` could mean a gate that is too strict as much as a loop that does not help.

### Optimizer interface

`propose(provider, episode_id, run_id, quarantine_dir, active_editable_text, current_area_names, retired_area_names, summarize_template, rewrite_template, input_path) -> 3 candidate texts in quarantine/<run id>/`; it checks the kill file itself before each call. A candidate is the replacement text of the prompt's **editable region only**. The promoter builds the full prompt by inserting that text into the incumbent's fixed lines, so fixed lines and placeholders cannot change by construction. The default proposer summarizes the corrections into mistake patterns (one call), then rewrites the editable region under three fixed variants (three calls). A DSPy GEPA or MIPROv2 proposer could replace it behind the same signature, as a module outside `rsi.optimizer` added by amendment (Q5 passed on a toy task; it would have to show it helps on this task).

### Promotion gate

1.  **Candidate checks** (before any scoring; owned by `promoter/checks.py`): editable text within an absolute length range; none of the placeholders, the INSTRUCTIONS markers, triple quotes, or a line exactly equal to `Message:`; no URL and no whole-word match of the forbidden-term list; no run of `copy_check_chars` characters copied from the first `example_chars` characters of the messages in the run's optimizer input; no name of a retired area in any sentence added or changed relative to the incumbent. Failed candidates are dropped; if none survive, the run ends `rejected` with reason `no_valid_candidate`.
2.  **Rank.** Each survivor and the incumbent are scored on gate set A (the incumbent is scored again in every attempt, because the retrieved examples change as labels accumulate and incumbent and candidates must see the same examples). The largest gain wins; ties go to the lower candidate id. Gate A makes no pass or fail decision.
3.  **Confirm.** The winner and the incumbent are scored on a fresh gate set B. The winner must gain at least `gate_min_gain` points and a one-sided paired bootstrap must give p < `gate_alpha`. (At these sizes the p-value condition is stricter than the gain condition; the gain condition is a stated floor.)
4.  **Promote.** The pointer moves only if step 3 passes. The runner stores the outcome in all cases.
5.  **Stated limits.** With 120 items in gate B and about 20% of items on which two prompts differ, a true +8-point gain is accepted about 62% of the time, a true +4 about 25%, and a true 0 about 5%; over 6 runs a false promotion is possible (about 26% worst case). The plan's power test checks the first and last figures by simulation.

### Rollback, atomicity and kill file

A prompt bundle is a folder `prompts/bundles/NNNN/` holding `prompt.md` and `meta.json`. `prompts/ACTIVE` holds the bundle id. The promoter checks the kill file immediately before moving the pointer, writes a temporary file and renames it over `ACTIVE`. The runner is a single process, so no lock is needed. Rollback is the same rename to an earlier id, done by hand. `prompts/baseline.md` is never edited by any program.

## Data Model (entity level)

Per (arm, seed), one SQLite database in WAL mode (`rsi.db`); the model-call log and cache is one shared file per seed. DDL is in the plan.

*   **Append-only (a trigger rejects UPDATE and DELETE):** `messages`, `decisions`, `overrides`, `override_resolutions`, `labels`, `label_uses`, `scores`, `promotions`, `audit_log` and, in the shared file, `calls`. This protects against accidental writes by application code; it does not stop code that can drop the triggers.
*   **Mutable by design:** `assignments`, `episodes`, `improvement_runs`.
*   **Invariants:** one decision per message; every score row names the kind, the set and the prompt that was scored (a bundle id, a candidate id, or an arm D classifier id); every promotion points to a run; every call has a stored request hash; `team.yaml` is written only by the admin writer (each write has an `audit_log` row), and `prompts/bundles/` and `ACTIVE` only by the promoter.

## Open Questions

Stage 0 answered Q1 to Q4 and Q6 (Q5 dropped) with the thresholds below; Q3's volume check and the Q6 re-check continue through the Stage 2 and 3 pilots.

| # | Question | Pass threshold | If it fails (in this order) | Status on 2026-12-11 |
| --- | --- | --- | --- | --- |
| Q1 | Does Bedrock with the chosen models work as a plain classifier? | At least 97% schema-valid JSON over 100 calls, using the plan's fixed prompt line that names the three output keys and the spike's own `jsonschema` check (re-verified with the real code in the Stage 2 pilot); at most 2 of 10 bait tickets obeyed (5 injection, 3 file read, 2 credential read; Converse has no tools or file access, so only obedience in the answer is checked). The earlier threshold was 0 of 10; no tested model reaches 0, so the defence is the gate and the candidate checks (R5), not the model | Another Bedrock model; a Codex path by amendment | **Passed in Stage 0:** 100 of 100 valid; 1 of 10 bait obeyed (one injection; file-read and credential bait ignored). Injection area-obeyed out of 5: Nova Lite 1, Mistral Large 3 2, Nova 2 Lite 2, Nova Pro 3, Qwen3-32B 3, so Nova Lite is the most resistant tested; it gave P1 on 4 of the 5 injection tickets, so priority is more exposed than area |
| Q2 | Is output stable enough? | At temperature 0, area and priority agree between two runs of the same request in at least 90% of 100 requests | Majority vote of 3 calls for audit scoring only (adds about 1,800 calls per seed); another model; wider intervals | **Passed in Stage 0:** 97% area and priority (96% including `is_ticket`) on Nova Lite, 100 requests twice |
| Q3 | Does the time and money budget fit? | Projected wall-clock for the planned calls at the measured throughput is at most 7 days; the Stage 2 and 3 pilots run without a throttling or quota error that persists after backoff; the estimated bill for the full plan is at most the cost cap in the plan | Backoff and pause-and-resume; fewer workers; smaller model; scale-down order | **Passed in Stage 0:** 9.25 calls/s at 8 workers with no errors, so the 47,000 planned calls take about 85 minutes; at 16 workers 62 of 160 calls were throttled, so 8 workers is the setting and backoff is required; Stage 0's 800 calls cost about $0.02 |
| Q4 | Can the data be used? | At least 4,000 usable bugs after dedup; at least 6 areas with at least 300 each; each version-2 half at least 150; terms of use read and acceptable | Merge areas; Mendeley Help Desk set; template generator labeled "weaker evidence" | **Passed in Stage 0:** 8,578 usable bugs (cap 400 per component); 8 areas, each at least 400; version-2 halves 1,036 and 1,200. Bugzilla's robots.txt disallows crawling (crawl delay 30 s); the documented REST API was used at one request per second, about 40 requests in all. Mozilla's terms treat bug content as public contributions. Raw and full data stay out of git and are not redistributed |
| Q5 | Does a DSPy optimizer run on the provider? | (dropped) | | **Dropped 2026-12-12:** DSPy is not part of this plan; a toy GEPA run on the ChatGPT-login backend passed on 2026-12-11 and was not repeated on Bedrock |
| Q6 | Is the task learnable with room to improve? | On policy-version-1 labels, with floor, ceiling and baseline measured as joint accuracy: floor (most common area-priority pair) at most 0.20; TF-IDF plus logistic regression at least floor + 0.30; baseline prompt on 150 tickets at least floor + 0.15 and at most ceiling − 0.10. The baseline wording may be revised in Stage 0 only for format or clarity failures, recorded, and is frozen at Stage 0 exit | Change the severity mapping or area grouping and repeat; then Mendeley | **Passed in Stage 0 under these thresholds:** floor 0.146, ceiling 0.543 (area 0.750, priority 0.713), baseline 0.340 (area 0.633, priority 0.533; 0 invalid). Two changes were made after seeing data (recorded in `docs/research/STAGE0.md`): the severity mapping, and these thresholds, which replace absolute guesses (ceiling 0.65, baseline 0.35 to 0.80) that the balanced priority axis could not meet |
| Q7 | Is the scripted human realistic? | Cannot be answered in a simulation | Stated limit in results | Deferred |

## Alternatives Considered

### Alt 1: Run on real team traffic

*   **Pros**: results describe a real team.
*   **Cons**: a small team produces 1 to 5 corrections a week, so 150 labels take months, and drift cannot be created on demand.
*   **Reason for Rejection**: the question needs many corrections and controlled drift. Real traffic returns after the loop works.

### Alt 2: LLM-written synthetic tickets

*   **Pros**: unlimited volume, labels known by construction.
*   **Cons**: the model family that writes tickets also triages them, so accuracy is inflated by shared style.
*   **Reason for Rejection**: public ticket text has independent authorship. A template generator remains the last-resort fallback, labeled weaker evidence.

### Alt 3: Run the loop nightly in CI

*   **Pros**: matches the original idea and runs unattended.
*   **Cons**: OpenAI's [Codex authentication page](https://developers.openai.com/codex/auth) does document a stored-login pattern for trusted private CI runners (`codex login --with-access-token`) but recommends API keys for automation; a scheduler adds secrets without helping the research question.
*   **Reason for Rejection**: the simulator runs locally and attended. Revisit with an API key at integration.

### Alt 4: Let the optimizer learn ownership from overrides

*   **Pros**: closer to a fully self-improving system.
*   **Cons**: reassignments often reflect vacation or load, so churn becomes training noise, and ownership changes are not visible in ticket text.
*   **Reason for Rejection**: owner stays in a human-owned table; a future proposal mechanism suggests changes and a person applies them.

### Alt 5: One fixed holdout instead of rank-then-confirm

*   **Pros**: simpler, fewer labels.
*   **Cons**: choosing the best of several candidates on one set inflates the winner's score, and reuse across runs makes the set part of training.
*   **Reason for Rejection**: gate A ranks, a fresh gate B confirms, the audit set only reports.

### Alt 6: ChatGPT login (Codex CLI or DSPy backend) instead of AWS Bedrock

*   **Pros**: uses the author's existing subscription, no per-token bill.
*   **Cons**: the official CLI is about 40 times slower with about 16,000 tokens of overhead per call and cannot set temperature; the fast DSPy backend is a third-party use of the login token with unconfirmed terms; both are subject to an unobserved consumer usage cap.
*   **Reason for Rejection**: Bedrock is documented for programmatic use, faster, settable to temperature 0, and the estimated total bill is a few dollars. The Codex paths stay behind the same provider interface as fallbacks.

## Risks and Mitigations

| # | Risk | Mitigation | Residual |
| --- | --- | --- | --- |
| R1 | Bedrock cost, quota or access problems: a surprise bill from a bug that loops, throttling under load, a model marked Legacy or withdrawn mid-project (Llama 3.3 already returns "Legacy"), an expired credential, or a region or account policy change | Cache every response; per-episode call caps and a global `cost_cap_usd` checked from the token counts Bedrock returns; backoff then pause-and-resume; the model id is verified at the freeze and recorded per call; a Codex path as fallback by amendment | Low to medium. The bill is small but the cap must be set before any large run |
| R2 | Model changes or is withdrawn during the run | Pinned model id and temperature, interleaved arms, model recorded per call, ids re-checked at the freeze | Low to medium |
| R3 | Gate overfitting | Rank on A, confirm on fresh B, audit read only to report | Medium (about 26% worst-case false promotion over 6 runs) |
| R4 | Label noise teaches the optimizer team churn | Eligibility rule, settle period, noise rates varied in one sensitivity run | Medium |
| R5 | Prompt injection through ticket text | Excerpts quoted as data; candidate checks; adversarial tickets run as an attended real-provider check; promotion decided by scores | Medium. A narrow trigger rule that helps on the gate cannot be told from an injected one by score; reports list every changed instruction sentence for human reading |
| R6 | Optimizer code reaches protected files (no OS separation in Phase 1) | Optimizer module receives paths to text files and a provider handle only; architecture test on its imports. On the DSPy path the model has no tools; on the CLI path the sandbox is read-only, which still permits reads, so bait tickets include token-read attempts | Medium until OS separation exists; acceptable only with simulated data |
| R7 | Optimizer exhausts the budget | Per-run proposer cap and per-episode cap; kill file checked before each proposer call | Low |
| R8 | Scripted human unrealistic | One sensitivity run at a harsher setting; limit stated | High, unavoidable |
| R9 | Results do not transfer | Limit stated in every report | High |
| R10 | Drift never recovered, or arm C's stale area names hurt it | A valid result, reported as such | Not a defect |
| R11 | Public data in the model's training inflates absolute accuracy | Compare arms only; state the caveat | Medium |
| R12 | Quota, time or money does not fit the plan | Budget and cost derivation, pre-registered scale-down, pause and resume, `cost_cap_usd` | Low on Bedrock |
| R13 | Gate too weak to ever promote, or experiment underpowered | Offline power test; pilot effect estimate recorded before the freeze | Medium |

## Non-Functional Requirements

*   **Security.** Enforced by structure and tests: only the admin writer writes `team.yaml`; the optimizer writes only quarantine; only the promoter writes `prompts/bundles/` and `ACTIVE`; AWS credentials come from a named profile outside the repository and never appear in logs or the database; model output is validated against a schema.
*   **Reproducibility.** Each episode records dataset hash, model, provider version, seed, call counts and git commit; each decision records its prompt hash. The same seed plus the cache reproduces an episode.
*   **Concurrency.** SQLite WAL with short transactions (the runner is a single process; no cross-process write contention is designed for). Model calls for a batch run in a worker pool; one thread processes results in message order, so database write order is deterministic.

## Verification

The plan holds the build, test, static-analysis, coverage and smoke commands and the test matrix. The experiment follows `config/prereg.yaml` exactly. Thresholds that need calibration (`gate_b_size`) are fixed before the freeze using the Stage 3 power test.

## Addendum (2026-12-13): exploratory arm E

After the headline verdict (fail), the user asked for one exploratory arm: E keeps arm B's frozen prompt and retrieved examples, and the loop evolves the retrieval settings (number of examples, example length, similarity floor, recency weighting, per-area cap, order) instead of the prompt text, judged on a 1,000-ticket set so gains of about 2 to 4 points can be seen. It runs on the headline seeds, stream and audit sets and is compared with the stored A to D results. It is not part of the pre-registered test. Details: `implementation_plan.md` section 10.

## Additional Resources

*   [Amazon Bedrock Converse API](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html) and [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)
*   [Codex authentication (OpenAI)](https://developers.openai.com/codex/auth); [Codex CLI](https://github.com/openai/codex) (fallback paths)
*   [DSPy](https://github.com/stanfordnlp/dspy) (GEPA, MIPROv2; the built-in Codex backend `dspy.lm15.OpenAICodexLM`)
*   [Bugzilla REST API](https://bmo.readthedocs.io/en/latest/api/core/v1/bug.html) and [Mozilla Bugzilla](https://bugzilla.mozilla.org)
*   [DeepTriage: bug triage on Mozilla data](https://arxiv.org/pdf/1801.01275); [Mendeley Help Desk Tickets](https://data.mendeley.com/datasets/btm76zndnt)
*   The author's Shipyard repository (`github.com/Shrinet82/shipyard`): the Codex sign-in flow, relevant only if a Codex fallback path is added; no Shipyard module is imported.
*   `docs/research/STAGE0_bedrock_findings.md`: the Bedrock measurements and prices quoted above.
*   `docs/research/STAGE0_codex_findings.md`: the measurements quoted above (its latency line "about 10 s per call" means effective throughput; its "32,000 calls is 60 to 90 hours" is superseded by the plan's 73 to 115 hours).

## Future Improvements

In rough order:

1.  OS-level separation of the optimizer (separate Linux user, model gateway socket, adversarial file-read test), the promotion lock, safe file reads and swap tests; mandatory before real tickets or credentials.
2.  Ownership proposals from overrides, the permissions dashboard, automatic live revert, out-of-office and backup owners.
3.  Ownership drift and a priority-rule drift as extra experiment conditions.
4.  A compute-matched control and a hand-tuned few-shot control.
5.  Real chat and tracker adapters, scheduled runs with an API key.
6.  The self-compiling wiki, only if a stale-answer test shows more than 10% stale citations.
7.  A meta level: a second loop that edits the proposer templates, judged on episodes the first loop never saw. Only this earns the word "recursive".

--------------------------------------------------------------------------------

*Drafted with EGM*
