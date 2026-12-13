# Goldfish Review Report

**Target:** `/home/shrinet82/projects/RSI/design_draft.md` (lines 1-379, full file)

**Context:** The project directory has no code, so `egm-codebase-details` was not requested. No reviewer was given `concepts_brief.md`. Each judged the draft as a fresh reader. Findings from the five reviewers are deduplicated. Where reviewers rated one issue differently, the highest severity is used.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-implementation-readiness` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |

**Overall verdict:** Not ready to implement. The framing is strong. It states plainly that the work is a simulation, it has three arms, it admits "B matches C" as a valid result, and it uses pointer-based rollback. The draft has 9 Blockers and 22 Majors. They fall into four groups:

- The drift and ownership story does not connect to what the loop can edit.
- Ground truth and metrics are undefined.
- The parameters, schemas and tests an implementer needs are missing.
- The document lacks a Risks section, and its alternatives do not meet the standard.

## Severity Summary

| Severity | Count |
| --- | --- |
| Blocker | 9 |
| Major | 22 |
| Nit | 14 |

## Prioritized Findings (Blockers -> Major -> Nits)

## Blockers

### Drift recovery contradicts the ownership design - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-structural`
* **Affected Scope:** CUJ 4 (lines 75-79); Non-Goals (line 43); CUJ 6 (line 91); Triage service and Optimizer components (lines 151, 155-157); Alternative D (line 192); `policy.py`, `team.yaml` and `routing/` entries (lines 271, 341-347)
* **Discrepancy Description**: The model classifies only area and priority. Owner comes from a fixed table built from `team.yaml`. No automated process may write that file, and the optimizer may write only `prompts/` and `routing/`. Yet CUJ 4 drifts the policy with "new teammate, renamed service" and promises recovery.
  * The draft never says who updates `team.yaml` or the closed output sets during an unattended 30-week simulation. If the simulator updates it, that is an automated writer on a protected file. If nobody does, owner accuracy cannot recover.
  * Alternative D says the loop "only proposes `team.yaml` edits for human approval". No component, interface, file or CUJ produces those proposals. Only the dashboard lists them (lines 157, 339).
  * `routing/` is allowlisted for the optimizer but never defined. Its relation to the owner table is unstated.
  * A "renamed service" is not visible in public ticket text.
* **Rationale & Recommendation**: State which fields the loop can improve (area and priority, or also owner) and which drift types it can fix. Classify each drift event accordingly. Name who applies owner and closed-set changes in the simulation, for example a simulated admin step with an audited writer that is separate from the optimizer. Define `routing/`. Add the `team.yaml` proposal producer to the architecture and file list, or remove the claim.

### Ground truth, label provenance and accuracy metric are undefined - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** Simulator component (line 149); Data splits (line 166); `policy.py`, `tickets.py`, `gate.py` entries (lines 271, 275, 319); Stage 2 go/no-go (line 239); Q4 (line 50)
* **Discrepancy Description**: Mapping each public ticket to a hidden-policy area is the foundation of the experiment, and no method is given. NLBSE, Mendeley and the Mozilla sets use different label schemes. The draft does not say where true priority comes from. A random mapping makes the task unlearnable, and a keyword mapping may make it trivial.
  * It does not say how gate and audit labels are produced. If the hidden policy acts as an oracle at each gate refresh, the loop gets perfect labels exactly when drift occurs. That weakens the claim that the bot learns from human corrections.
  * "Accuracy" is never defined. It could be area, priority, owner, or all three, and it does not say how unsure and no-ticket outcomes are scored.
  * The Stage 2 threshold ("high enough") has no number.
  * If Q4 drops every dataset, there is no fallback, and Alternative B rules out synthetic text.
* **Rationale & Recommendation**: Specify the area and priority derivation per data source with a worked example. Name the label source for each split. State and justify whether gate refresh uses oracle labels, and report the labeling cost. Define the metric per field and jointly, and say how unsure and no-ticket outcomes count. Give a numeric Stage 2 threshold and a fallback data plan.

### Alternatives rejections are attributed to the author or to unlinked reviewers - Severity: Blocker
* **Reviewer Lens:** `egm-structural`, `egm-design`, `egm-comprehension`
* **Affected Scope:** Alternatives Considered (lines 168-204, especially 174, 185, 186, 191, 192, 198, 204)
* **Discrepancy Description**: Every "Reason for Rejection" says "Rejected by author", which states a decision and not a trade-off.
  * Alternative D adds "Reviewers advised against it" with no link, which the standard prohibits.
  * Alternative C cites "OpenAI's docs do not recommend [the login] for CI" with no specific link. It never says why the login was chosen in the first place.
  * Alternative B's reason ("public ticket text is used instead") restates the decision.
  * Several cons are asserted without analysis, such as "team churn becomes noise" and "acceptance rate can be gamed".
* **Rationale & Recommendation**: Replace each rationale with a concrete trade-off covering cost, complexity, measurement validity or scope. Link the reviewer discussion and the OpenAI doc, or drop the claims. Remove "by author".

### No Risks & Mitigations section - Severity: Blocker
* **Reviewer Lens:** `egm-structural`, `egm-design`, `egm-comprehension`
* **Affected Scope:** Whole document; nearest content is Open Questions (lines 45-53), The Problem (lines 21-27) and Non-Functional Requirements (lines 208-213)
* **Discrepancy Description**: The standard requires failure modes, security implications, scalability limits and mitigations in one section. The draft scatters partial controls across three places. Scalability limits are absent, and residual risk is not discussed. Line 19's "a guarantee it cannot damage itself" has no stated residual risk behind it.
* **Rationale & Recommendation**: Add an H2 "Risks & Mitigations" table with columns for risk, failure mode, impact, mitigation, owner and residual risk. Cover at least:
  * login or cap exhaustion, and the terms-of-use risk of automating a consumer login;
  * unpinned model drift (Q2);
  * gate overfitting and winner's curse;
  * label-noise poisoning;
  * prompt injection through ticket text and the summary;
  * proxy abuse;
  * false reverts;
  * kill-switch races;
  * a scripted human that is not realistic;
  * simulator results that do not transfer to a real team;
  * meta-metric noise;
  * drift that is never recovered;
  * dashboard exposure.

### Zero-decision rule violated: many parameters left to the implementer - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** Lines 73, 79, 155-156, 291, 311, 319, 330, 374 (CUJ 3 and 4, Optimizer, Promoter, `core.py`, `store.py`, `gate.py`, `few_shot.py`, Verification Plan)
* **Discrepancy Description**: Each of these is undefined:
  * the confidence threshold, and the source of a confidence signal when the model returns closed-set labels;
  * the diff-size limit;
  * the banned-content lists and matching rules for URLs, tool names and "ignore previous";
  * the label quiet period;
  * the few-shot `k` and similarity measure for arm B;
  * the paired-test statistic, resample count, alpha and sidedness;
  * whether "4 points" applies to the point estimate or to a CI bound;
  * the CUJ 4 recovery number and target;
  * the CUJ 3 trigger, since Alternative C removed the scheduled job;
  * what "hold across those settings" means (line 374).
* **Rationale & Recommendation**: Add a parameters table with name, value, unit, owning file and rationale. For values that are not yet known, name the Stage 0 measurement that sets them and where the result is recorded. This table can also be the single authoritative home for constants that are now repeated across CUJs, NFRs and the file list.

### No data schemas or interface signatures - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** Lines 122, 130, 155-156, 254, 259, 305, 311, 327, 341, 345 (Triage, Label store, Optimizer input, `interfaces.py`, `team.yaml`, ledger, prompts)
* **Discrepancy Description**: These are undefined:
  * the issue record (types and ID format);
  * the area and priority sets;
  * the SQLite schemas for decisions, overrides, labels and audit entries;
  * the label record;
  * the optimizer input file, including who produces the "short normalized summary" (if an LLM writes it from raw chat, the "no raw chat text" claim fails);
  * the quarantine layout and what the 5-candidate cap counts;
  * the `prompts/vNNNN.md` format, the contents of `ACTIVE`, and atomicity of the pointer move;
  * the `team.yaml` schema;
  * the ledger fields;
  * method signatures, error types and the "paused" state for `ChatAdapter`, `ModelProvider` and `Clock`.
* **Rationale & Recommendation**: Add a Data Model section with DDL, YAML and JSON examples or dataclasses, and signatures for every interface.

### Open Questions Q1-Q5 and Q7 gate core design with no decision branches - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** Open Questions (lines 45-53); Stage 0 exit (line 237); `propose.py`, providers (lines 257-263, 313-315)
* **Discrepancy Description**: The plan builds both providers. Q1 may replace DSPy with a custom loop, which changes `propose.py` entirely, and the draft never says whether DSPy is a dependency. If Q2 is "no", "every run re-baselines", and the draft does not say how that works with the cache key or the ledger. The Stage 0 exit does not say where answers are recorded or how later stages change.
* **Rationale & Recommendation**: Write the decision rule for each outcome of Q1-Q5 and Q7, or split the plan into Stage 0 now and Stages 1 onward after the spike.

### File list is not a usable write allowlist or stage map - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** Stages and Target Files (lines 235-363)
* **Discrepancy Description**: Several entries are directories or bundles instead of paths: `tests/`, `data/`, `docs/`, `routing/`, `dashboard/templates/`, and items 23, 25 and 29.
  * Missing files:
    * package `__init__.py` files;
    * the call-limited proxy;
    * the kill-switch flag path and check;
    * a caps and config file;
    * experiment metrics and report code;
    * the guard that enforces sealed-audit access;
    * the arm A runner;
    * the `team.yaml` proposal generator;
    * a deterministic test provider;
    * `.gitignore`.
  * Files are not mapped to stages. Stage 0, 4 and 6 have no files, and Stage 2 dependencies (arm B needs the human, label store and corrected tickets) are not listed.
  * Line 247 hard-codes an absolute machine path.
* **Rationale & Recommendation**: Use exact paths, add the missing files, and add a per-stage create/modify table with a build-and-test checkpoint. Use "repository root" in place of the absolute path.

### Test plan lists categories, not cases - Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `tests/` entry (line 359); Verification Plan (lines 365-374)
* **Discrepancy Description**: "Seniority rule cases" and "gate statistics on fixed fixtures" give no inputs or expected outputs.
  * The five negative tests have no defined behavior. Duplicate delivery and ambiguous thread are specified nowhere else.
  * Several components have no tests: `cache.py` (hits, caps, resume), `docs_qa.py`, `few_shot.py`, the ledger, the dashboard (audit append, localhost bind), label settling, redaction, injection handling and the live-drift revert (only "rollback" is listed).
  * The safety tests depend on an isolation mechanism that is not chosen.
* **Rationale & Recommendation**: Add a per-file test matrix with named cases, inputs, expected outputs and the stage in which each must pass. Cover every CUJ.

## Major

### No call or ticket budget, and the caps do not reconcile with the workload - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-zoom-out`, `egm-implementation-readiness`, `egm-comprehension`, `egm-structural`
* **Affected Scope:** Q3 (line 49); Simulator (line 149); Data splits (line 166); Cost and rate (line 211); `gate.py` (line 319); Stage 2 (line 239)
* **Discrepancy Description**: The stream is 80 tickets x 30 weeks, which is 2,400 triage calls per arm per seed. Across 3 arms and 5 seeds that is about 36,000 calls before gate scoring and audits. One gate evaluation (5 candidates plus a baseline on 200 items) is about 1,200 calls against a 1,500 per-run cap that must also cover proposer calls. The cache helps only on identical requests, so every new prompt invalidates it. Stage 4's 6x re-runs multiply the total. The weekly cap is unknown. The splits need roughly 4,000 or more de-duplicated, mapped tickets, and no dataset is confirmed large enough. "Run" is ambiguous (an arm replay or an improvement run).
* **Rationale & Recommendation**: Add a back-of-envelope call and ticket budget per stage with a go/no-go if it does not fit. Define "run". Reduce scale (shorter horizon, fewer tickets per week, a single dataset first) and reconcile the 1,500 cap with gate cost, for example by caching baseline scores or lowering the candidate count.

### Promotion statistics are under-specified and prone to selection effects - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** CUJ 3 (line 73); Experiment design (line 162); `gate.py` (line 319); Problem 2 (line 24)
* **Discrepancy Description**: With 200 gate items, a 4-point gain is about 8 tickets. A per-area 3-point loss limit is about one ticket per area, and small or empty areas are not handled. Up to 5 candidates per run, repeated over about 10 runs on a gate set that refreshes only at drift, recreate the selection effect that Problem 2 says the design avoids. No multiple-comparison correction is mentioned, and "exact-match" does not say what is matched. Including the table-derived owner conflates prompt quality with the table.
* **Rationale & Recommendation**: Specify the test parameters and a correction for the number of candidates. Replace the per-area limit with a test that has a minimum area sample. Rotate or refresh gate items or add a confirmation set. Add a null-simulation test with random-edit candidates to measure the false-promotion rate.

### Live-drift revert is noisy and conflicts with real drift - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** CUJ 5 (lines 81-85); Promoter (lines 156, 323)
* **Discrepancy Description**: An 8-point rise over a 60-ticket window is about 1 sigma. The standard error of the difference is around 7 points at a roughly 20% override rate, and the 25% non-error overrides add noise. False reverts are likely.
  * The same override-rate rise is how CUJ 4 describes real drift, so a good prompt promoted near week 10 or 20 would be reverted.
  * The draft does not say who runs the monitor, when it runs, how long after promotion it waits, or what the minimum sample or cooldown is.
  * It does not say whether a reverted candidate is blacklisted, or which version is restored after consecutive promotions.
* **Rationale & Recommendation**: Specify a statistic with a minimum sample, a post-promotion evaluation period, attribution against drift (suppress reverts around known drift windows, or compare to a counterfactual), and anti-flapping rules. Add a test for each.

### Privilege-split mechanism is asserted, not designed - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-zoom-out`, `egm-implementation-readiness`, `egm-comprehension`, `egm-structural`
* **Affected Scope:** Architecture diagram (lines 103-145); Optimizer (line 155); NFR Security (line 210); Safety tests (line 373)
* **Discrepancy Description**: No isolation mechanism is named (OS user, container, restricted subprocess or file permissions), so a same-user process can read token files, the gate set and the audit set.
  * The "call-limited proxy the promoter controls" appears in the Optimizer text only. It has no box in the diagram, no file, no protocol and no owner.
  * The diagram shows no path from the optimizer to a model.
  * The draft does not say who holds the login tokens, or whether the optimizer can read the gate set.
  * The path allowlist does not say how symlinks, `..` or new subdirectories are handled.
  * "Delimited fields" have no format.
* **Rationale & Recommendation**: Pick and document the simplest enforcement that works locally. One option is a subprocess that receives a budgeted `ModelProvider` handle through the existing cache and counter layer, with no token path in its environment. Add the proxy to the diagram and file list only if it is a separate component. Add a trust-boundary table (component, filesystem and network access, credentials, datasets readable). Give the allowlist algorithm and a test per bypass.

### Prompt-injection defenses rely on blocklists, and the summary producer is undefined - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-comprehension`
* **Affected Scope:** Optimizer (line 155); NFR Security (line 210); `tests/` (line 359)
* **Discrepancy Description**: String blocklists ("ignore previous", URLs, tool names) are trivially bypassed by paraphrase. The draft does not say who writes the "short normalized summary". If an LLM writes it from raw ticket text, injection passes through the summarizer into the optimizer. The negative tests include no injection case.
* **Rationale & Recommendation**: Make the normalizer deterministic redaction, or a quarantined LLM stage with a strict output schema. Add an adversarial injection set covering tickets and candidate diffs. State that gate scoring is the main defense and the blocklist is secondary.

### Sealed audit set is sealed by convention and the decision rule is not pre-registered - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** G3 (line 31); Experiment design (line 162); Data splits (line 166); `data/` (line 353); Verification Plan (line 374)
* **Discrepancy Description**: The audit set is read at each drift boundary and at the end, and also in Stage 2 baselines and Stage 4 re-runs. The developer sees the results and can tune the loop, simulator or human model afterwards. "Stored read-only" is a file permission that does not stop a same-user process. No component or file is responsible for reading and scoring the audit set.
  * G3 does not say whether the mean across seeds or each seed must pass.
  * Paired CIs over audit tickets do not capture seed variance, because the same tickets appear in every seed.
  * n=5 gives wide intervals.
  * "Hold across those settings" does not say all 6 settings or which arms.
* **Rationale & Recommendation**: Pre-register the metric, test, arms, settings and pass criterion. Hold out a final audit set that is touched once. Enforce access technically with a single audit-reading component. Resample over both seeds and tickets.

### Authority rule, override outcomes and label rules are incomplete and inconsistent with CUJ 2 - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`, `egm-design`
* **Affected Scope:** CUJ 2 (lines 63-67); Authority checker and Label store (lines 154, 301-303, 309-311)
* **Discrepancy Description**: CUJ 2 uses rank only and has two outcomes. `authority.py` adds area owner, reason and time since decision, plus a third outcome, "ignored", that no rule defines.
  * Undefined cases:
    * the bot's rank as initial setter;
    * equal-rank behavior (peers can ping-pong);
    * how out-of-office and area-owner status feed in;
    * what happens after the author approves a contested override;
    * whether contested overrides ever become labels.
  * The "bot wrong" reason is not captured from the scripted human, and the quiet period has no value.
* **Rationale & Recommendation**: Give a decision table with examples and numeric parameters, and test each case.

### Label pipeline and human noise model are inconsistent - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** Q6 (line 53); CUJ 3 (line 71); Label store (line 154)
* **Discrepancy Description**: The label store keeps only reason "bot wrong". If the scripted human tags reasons truthfully, non-error overrides are filtered by construction and the Q6 realism test is moot. If the reason is noisy, the draft does not say so. Missed errors leave unlabeled tickets treated as correct, which biases labels. The "30 new verified labels" trigger arrives only every several weeks at moderate error rates.
* **Rationale & Recommendation**: Specify the reason-field noise model, the quiet period and the trigger rule. Log how many labels are noisy. Vary the 30% missed-error rate as well as the non-error rate in the Verification Plan.

### Oracle leakage at gate refresh and recovery measured on the selection set - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** CUJ 4 (lines 75-79); Data splits (line 166)
* **Discrepancy Description**: The gate set is refreshed at drift using the hidden policy, which a real team lacks. Recovery is measured on that same gate set, which is not independent. The timing between drift and refresh is undefined, so a stale gate set can reject good adaptive candidates. "Within a stated number of tickets" has no number.
* **Rationale & Recommendation**: Say who triggers the refresh and what it costs. Measure recovery on the audit set or on live override rate. Fill in the ticket-count threshold.

### Undefined project vocabulary and dependence on an external document - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`, `egm-design`, `egm-zoom-out`
* **Affected Scope:** Overview (line 15); G1-G5 (lines 29-33); Non-Goals (lines 39-41); Component list (line 158); Stages (lines 237-243)
* **Discrepancy Description**: "Scope 1/2/3/4a/4b" and "decisions 1 to 16" are never defined in this document. Scope and Stage numbers are mixed (Scope 4b is Stage 5, in line 158). Arms A and B appear in G3 before they are defined, and arm C is used in CUJ 4 before line 162. "Ledger", "stale-answer gate", "proposer", "critic" and "quarantine" are not defined. "Critic" has no component, and it is unclear whether the proposer is the optimizer. The promised glossary does not exist, and "DSPy" has no stated role.
* **Rationale & Recommendation**: Add a short terminology and Scope-to-Stage table near the Overview. Define arms A, B and C at first use. Restate the decisions that matter, or state that the document stands alone. Use one name per component.

### Optimizer implementation basis and DSPy role are ambiguous - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** Q1 (line 47); Stage 0 (line 237); `pyproject.toml` (line 250); `propose.py` (lines 313-315); Alternative E (line 197)
* **Discrepancy Description**: DSPy is pinned and tested in Stage 0, but the architecture and file list never say whether the optimizer uses it. The proposer algorithm is not described: how examples are presented, how candidates differ, and what "proposer instructions" and "optimizer configuration" mean for the meta level. `propose.py` reads like the Q1 fallback.
* **Rationale & Recommendation**: Decide the optimizer's implementation basis in the document and pin it. Describe the proposer step by step with named prompt-template files.

### Provider default and stub-versus-implementation inconsistency - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-implementation-readiness`
* **Affected Scope:** Model provider interface (line 152); `chatgpt_login.py` and `api_key.py` (lines 257-263)
* **Discrepancy Description**: A custom ChatGPT-login provider (device or OTP flow, refresh, tokens) is the primary path while Q1 and Q2 are unverified and the draft concedes the login is not recommended for CI. The API-key path, which DSPy supports, is called a "stub" at line 152 but a full implementation at line 261. Model name, temperature, seed and max tokens are unspecified, so "same seed gives the same cached responses" cannot be tested.
* **Rationale & Recommendation**: Consider making the API-key provider the Stage 0 baseline and adding the login provider only if Stage 0 passes. Fix the stub inconsistency. Specify model parameters and the weekly-cap definition, and define the "paused" resume protocol and the 2-hour timeout behavior. Add a deterministic fake provider for tests.

### Arms and experiment runner are under-specified, and arms are not compute-matched - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`, `egm-design`
* **Affected Scope:** Experiment design (line 162); Data splits (line 166); `runner.py` and `few_shot.py` (lines 281-283, 329-331)
* **Discrepancy Description**: These are unstated:
  * what the seed controls (stream order, human noise or model sampling);
  * whether arm A is `baseline.md` or `v0001.md`, and which one C starts from;
  * whether A and B use the seed set;
  * arm B's retrieval method, `k` and label timing compared with C's settling period;
  * whether arms get equal call budgets or run against the same model snapshot (with Q2 unresolved, unpinned runs must at least be interleaved);
  * the near-duplicate similarity measure and threshold.
  * C spends far more calls than A or B, and only G5 is reported per 1,000 calls.
* **Rationale & Recommendation**: Specify these details. Add a compute-matched control or report cost per point for G3. State the comparison rule.

### Goals without journeys, verification or stage exits (docs Q&A, G6, Stages 1, 4, 6) - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-design`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** G1, G6 (lines 29, 35); `docs_qa.py` (lines 297-299, 349-351); Stages (lines 237-243); Q5-Q7
* **Discrepancy Description**: Docs question answering has no CUJ, metric, negative tests, stage exit or mitigation for fabricated citations. Its algorithm and front-matter schema are undefined, and it cites commits in a project that is not a git repo. G6 has no verification and no issue-tracker interface, although real overrides happen in the tracker. Stages 4 and 6 have no exit criteria. Q5 and Q6 have no resolving stage. Stage 1 exit includes CUJ 7, which needs an improvement run that does not exist until Stage 3. The confidence signal for the "unsure" path is undefined.
* **Rationale & Recommendation**: Add a docs-QA CUJ and tests, or defer it. Add exit criteria for Stages 4 and 6 and assign a stage to every open question. Move CUJ 7 to Stage 3 or test it against a stub. Define the confidence source.

### Scope exceeds the first-build need: dashboard, authority subsystem, docs Q&A, meta level - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** G2 and G5 (lines 31-33); Dashboard (lines 157, 337-339); `authority.py` (lines 301-307); `docs_qa.py`; `propose_meta.py` (lines 333-335)
* **Discrepancy Description**: The root problem is demonstrating a gated loop. For a single local author, a kill-switch flag file and an editable `team.yaml` suffice. The authority checker exists mainly to serve the simulator's junior-versus-senior overrides. The meta-level file is a "Create" target although Stage 5 is conditional and Q7 says it may be unmeasurable. G5 reads as an unconditional goal.
* **Rationale & Recommendation**: Build the flag file, loader and a basic label filter first. Defer the dashboard, contested-override and out-of-office machinery, docs Q&A and the meta file until after the Stage 3 comparison, or mark them conditional. Reword G5.

### Meta level (Stage 5) is under-defined - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design`
* **Affected Scope:** G5 (line 33); Meta level (line 158); Stage 5 (line 242); `propose_meta.py` (lines 333-335)
* **Discrepancy Description**: "Accuracy gained per 1,000 calls", "unseen drift episodes" and "passes" have no formula, generation method, episode count or threshold. The human approval mechanism is not in the dashboard or the module. Editable files are not listed and conflict with the promoter allowlist of `prompts/` and `routing/`.
* **Rationale & Recommendation**: Define the metric, "unseen episode", the minimum episode count and the editable allowlist, or explicitly demote Stage 5 to exploratory.

### Dashboard, kill switch and ledger behavior are only feature lists - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design`, `egm-zoom-out`
* **Affected Scope:** CUJ 6 and 7 (lines 87-97); Dashboard (lines 157, 337-339); Ledger (lines 325-327); NFR (lines 211-213)
* **Discrepancy Description**: The dashboard has no routes, validation or storage, and concurrent `team.yaml` edits during triage reads are unhandled. The kill switch has two mechanisms (dashboard and flag file) with no source of truth, precedence, poll interval or scope (all triage, or only automated edits). There is no test for the localhost bind. The ledger's append-only property is not enforced, and the digest content, format and destination are undefined. The draft uses decision log, ledger, audit log and override events as four stores without saying which holds what.
* **Rationale & Recommendation**: Specify these behaviors, or consolidate into one store (the SQLite database) with tables for each, and say why a separate JSONL file is needed if kept. Record the kill switch race with promotion.

### Problem statement is thin on motivation and the guarantee is overclaimed - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`
* **Affected Scope:** The Problem (lines 17-27)
* **Discrepancy Description**: Motivation is "the author wants a system", with no statement of who benefits or what the research question is. The "guarantee it cannot damage itself" is not supported by stated residual risks.
* **Rationale & Recommendation**: State the user value, the research question and plain success criteria. Soften the guarantee wording or back it with the Risks section.

### Alternatives set omits the load-bearing design choices - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-design`, `egm-comprehension`
* **Affected Scope:** Alternatives Considered (lines 168-204)
* **Discrepancy Description**: Alternatives A, B, C and E concern environment and platform. Not evaluated are:
  * DSPy or an existing optimizer versus a custom loop;
  * a single fixed holdout versus the train/gate/sealed split, or cross-validation;
  * table versus model-chosen owner;
  * in-process versus a separate-process optimizer with a proxy;
  * a rule learner or fine-tuning versus prompt self-edit;
  * files and SQLite versus other stores;
  * a scripted human versus human-curated labels.
* **Rationale & Recommendation**: Add alternatives for these decisions with concrete rejection reasons.

### Section hierarchy misnested - Severity: Major
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Additional Resources and Future Improvements (lines 217, 225)
* **Discrepancy Description**: These are H3 headings after the H2 Non-Functional Requirements, so a reader or TOC treats them as children of the NFR section. The H2 Detailed Implementation Plan then resumes at line 233.
* **Rationale & Recommendation**: Promote both to H2 and move them to the end of the document.

### Architecture diagram omits components named in the text - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-zoom-out`
* **Affected Scope:** Architecture diagram (lines 103-145); Components (lines 147-158)
* **Discrepancy Description**: The diagram omits the proxy, authority checker, model provider and cache, ledger, live-drift monitor and meta level. The sealed audit note (line 144) floats outside any box. Atomicity is unspecified: `prompts/ACTIVE` and `routing/` must change together, but the pointer covers the prompt only, and a kill can race a promotion.
* **Rationale & Recommendation**: Update the diagram, add a bundle version covering routing and prompt, and specify an atomic rename.

### Dependencies and tooling not chosen - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-zoom-out`
* **Affected Scope:** `pyproject.toml` (lines 249-251); Verification Plan (lines 367-370); `gate.py` (line 318)
* **Discrepancy Description**: The Python version, dependencies, dashboard framework, YAML library, retrieval approach for arm B and statistics library are not chosen. `ruff` and `mypy` have no configuration. A paired bootstrap is specified as new code where `scipy.stats.bootstrap` or numpy would do.
* **Rationale & Recommendation**: Name each choice. Keep `gate.py` thin: scoring and thresholds.

### Scale of ticket data and Stage 0 data checks - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-implementation-readiness`
* **Affected Scope:** Q4 (line 50); Additional Resources (lines 220-222); `tickets.py` (line 275)
* **Discrepancy Description**: The plan needs roughly 4,000 or more unique de-duplicated tickets mapped to areas, drawn from up to three datasets whose licenses and fields are unchecked.
* **Rationale & Recommendation**: Start with one public dataset and state the minimum size required. Drop the other datasets until needed.

### Stage 3 exit conflicts with G3 wording - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** G3 (line 31); Stage 3 (line 240); Verification Plan (line 374)
* **Discrepancy Description**: G3 reads as a promised outcome (beat both arms by 4 points), while Stage 3 accepts "whichever arm wins" and the Verification Plan requires results to hold across 6 settings. G3 also does not say whether the gain must hold at every policy boundary or on average.
* **Rationale & Recommendation**: Reword G3 as a hypothesis to test and align it with the stage exit and verification rule.

## Nits

### Alternative letters collide with arm letters - Severity: Nit
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Alternatives (lines 170-204); arms (lines 31, 162)
* **Discrepancy Description**: "Alternative B" and "arm B" are different things.
* **Rationale & Recommendation**: Number the alternatives (Alt 1-6).

### Section names only loosely follow the standard - Severity: Nit
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** H2 headings
* **Discrepancy Description**: "The Problem", "Technical Plan (Architecture)" and separate Goals and Non-Goals H2s do not match the standard's names.
* **Rationale & Recommendation**: Use the standard's names for traceability.

### Open Questions precede the context needed to read them - Severity: Nit
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Open Questions (line 45)
* **Discrepancy Description**: Q1 uses Stage 0 and DSPy before either is explained.
* **Rationale & Recommendation**: Move Open Questions after the architecture, or add one line of context to each.

### Absolute machine path in the document - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** Line 247
* **Discrepancy Description**: `/home/shrinet82/projects/RSI` is hard-coded.
* **Rationale & Recommendation**: Use "the repository root".

### Inconsistent `---` separators and a hard-to-read ASCII diagram - Severity: Nit
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Lines 7, 206, 215, 231, 376; diagram (lines 104-143)
* **Discrepancy Description**: Separators appear between only some H2s. The boxes are non-uniform and the arrow labels are crowded.
* **Rationale & Recommendation**: Apply separators consistently and consider a Mermaid diagram or numbered data-flow list.

### Multi-artifact entries and a bundled `docs/` overlap in the file list - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`
* **Affected Scope:** Target files 23, 25, 26, 27 and 29 (lines 337-363)
* **Discrepancy Description**: Several entries cover multiple artifacts, and items 26 and 29 overlap under `docs/`. Some items are not architecture at all (glossary, sample docs, data manifest).
* **Rationale & Recommendation**: Split to one path per entry and collapse non-architecture items.

### Coverage target excludes the safety-critical and core packages - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** Verification Plan (line 370)
* **Discrepancy Description**: The 85% target covers `ownership/`, `promoter/` and `labels/` only. Optimizer isolation, the proxy, `triage/`, `sim/` and `optimizer/` have no bar. No file computes experiment statistics or reports. There is no per-stage exit command or smoke test.
* **Rationale & Recommendation**: Extend the targets, add an experiment-harness file and a smoke test.

### Identifier relationships and kill-switch details unspecified - Severity: Nit
* **Reviewer Lens:** `egm-comprehension`
* **Affected Scope:** Lines 29, 61, 95, 295
* **Discrepancy Description**: "Decision ID", "prompt version" and "prompt hash" are used interchangeably. The flag file has no path or semantics.
* **Rationale & Recommendation**: State how the identifiers relate and give the flag file path and semantics.

### Premature or redundant abstractions and parameter-level altitude - Severity: Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `Clock` and `ChatAdapter` (lines 150, 254); Target Files (lines 245-363); `ledger.py` weekly digest (lines 325-327)
* **Discrepancy Description**: `Clock` has no stated use outside simulated time, and the weekly digest appears in no goal or CUJ. Tuning constants repeat in CUJs, NFRs and the file list, and the persistence layer is spread over SQLite, JSONL, YAML and pointer files.
* **Rationale & Recommendation**: Keep the simulator boundary but do not design adapter features (redelivery, signatures) yet. Keep one Parameters table and consolidate logs into SQLite.

### Non-Goals contains a security invariant - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** Non-Goals (line 43)
* **Discrepancy Description**: "No automated process edits the evaluator, datasets, `team.yaml`, caps, workflows or secrets" is an invariant, not a non-goal.
* **Rationale & Recommendation**: Move it to the Security requirements.

### Glossary terms and header metadata - Severity: Nit
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** Lines 3-5, 254, 363
* **Discrepancy Description**: Goodhart, held-out and DSPy appear only in the glossary list, and the glossary does not yet exist. The `Status: Draft` header names no reviewers or approvers. The decisions in `concepts_brief.md` (line 15, 219) are not summarized.
* **Rationale & Recommendation**: Define the terms where they are used, add approvers, and inline a summary of the decisions.

### Concurrent SQLite writers and timeline - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** Technical Plan (line 101); Stages (lines 237-243)
* **Discrepancy Description**: The triage service, dashboard and promoter may write to SQLite concurrently, and no timeline or effort estimates exist beyond Stage 0.
* **Rationale & Recommendation**: Note the concurrency approach (for example WAL mode) and add effort estimates.

### `.gitignore` references a non-repo - Severity: Nit
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `data/` entry (line 353)
* **Discrepancy Description**: The entry says "git-ignored", but the project directory is not a git repo.
* **Rationale & Recommendation**: Initialize the repo as a Stage 0 step or drop the claim.

### Caching is both part of the provider interface and a separate wrapper - Severity: Nit
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** Lines 152, 265
* **Discrepancy Description**: Line 152 puts caching in the provider interface while line 265 makes it a separate wrapper.
* **Rationale & Recommendation**: Pick one and state it.
