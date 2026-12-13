# Goldfish Review Report (Round 5)

**Target:** `/home/shrinet82/projects/RSI/design.md` (Draft 4) and `/home/shrinet82/projects/RSI/implementation_plan.md` (Draft 5), judged as one set. Context: `/home/shrinet82/projects/RSI/docs/research/STAGE0_codex_findings.md`.
Line references: `D` = design.md, `P` = implementation_plan.md. Line numbers are the reviewers' citations; the fixture blocker (B1) was re-checked by the synthesizer against P91 and P98-P102.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-implementation-readiness` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |

`egm-codebase-details` was not requested (no code exists).

## Summary

* Blockers: 2. Majors: 13. Nits: about 20 (grouped).
* **Overall verdict: NOT READY** (two trivially fixable blockers, then a cluster of undefined behaviours around resume, audits and the freeze).
* All five reviewers independently confirmed the arithmetic that is not broken: call budget (484 / 3,576 / 5,500 / 27,500 / 28,900 / 25,080 / 31,400 / 14,100), wall-clock, gate power (62% / 25% / 5% / 26%), the three gate test cases, the verdict-parameter list in D16 against the V rows in P23-P33, the DDL keys, the writer/reader table, and test-matrix-to-stage coverage.
* Items introduced by the latest revision: `sim/scoring.py` and the `scores.prompt_ref` key are sound (gaps only in the contracts, M8). The `current_labels` staleness rule is stated identically in D and P and is tested (gap: M10). Problems come from the interactions: day-atomic resume x attempts x audits (M1, M2, M3), freeze guard x dataset x experiment id (M6, M7), global audit pool (M9).

---

## Blockers

### B1. The Stage 0 fixture size is arithmetically impossible - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension` (all five)
* **Affected Scope:** P91, P98-P102, P371 (`test_dataset`)
* **Discrepancy Description:** P91 requires a fixture of 400 records with at least 20 per listed component. P98 and P102 list 22 components in v1 (1+2+2+6+4+3+3+1), so the minimum is 440. `test_dataset` asserts the same condition, so it cannot pass. The Stage 0 exit and every Stage 1 test that uses `tests/fixtures/tickets_small.jsonl` depend on it. Merging areas into `general` does not remove components.
* **Rationale & Recommendation:** Raise the fixture to at least 500 records or lower the per-component minimum to 15 or fewer; re-check that the `small`-profile set sizes still fit.

### B2. The Stage 3 exit and `test_arm_c_smoke` ("at least one `promoted` row" with the fake) cannot be met reliably - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension` (all five; two rated it Major, three Blocker-level)
* **Affected Scope:** P61 (`small` profile), P82 (`fake_bonus_per_sentence` 0.03), P289, P321, P370
* **Discrepancy Description:** Under `small`, `gate_b_size` is 5 and `max_runs_per_episode` is 2. The fake gains only 0.03 accuracy per added sentence and draws deterministically per request hash, so candidate and incumbent draws are independent per item. A bootstrap p < 0.05 on 5 paired items needs about 3 wins and 0 losses (2 wins gives p about 0.08). Estimated chance of a promotion is about 5-12% over two attempts (structural lens estimated far lower). With the fixed seed 101 the exit passes or fails by hash luck, or a developer must invent tuning constants. P289 states "the fake's bonus makes this possible", which is false as specified.
* **Rationale & Recommendation:** Give the fake a deterministic promotion path: key per-item correctness on `message_id` (paired across prompts), and give the `small` profile a large bonus (about 0.4-0.5) or an explicit oracle mode where the better candidate is strictly better. Put the mode in the Parameters table, state which candidate wins, and state that the fake answers identically for identical requests (needed for A = C before the first promotion). Also say how the fake maps a request to truth and to a policy version after the drift.

---

## Majors

### M1. Day-atomic commit is not reconciled with the improvement attempt, filesystem effects, audits and counters - Severity: Major
* **Reviewer Lens:** all five (design, structural, implementation-readiness, zoom-out, comprehension)
* **Affected Scope:** P263, P282 (steps 6 and 7), P163-P169, P176, P345; D200, D203, D232
* **Discrepancy Description:**
  * P263 commits a day's rows plus `sim_position` in one transaction after all calls, yet the same paragraph marks an attempt left `running` as `failed` (`interrupted`). An `improvement_runs` row inside the day transaction cannot survive a crash, so `interrupted` is unreachable; if it commits separately, the "single transaction" claim is false.
  * Step 6 creates `prompts/bundles/NNNN`, `quarantine/`, `inputs/` and renames `ACTIVE`; these are file operations that do not roll back. A crash after the rename leaves `ACTIVE` on the new bundle with no `promotions` row. The replayed day then re-triages under a prompt from the future (different request hashes, different results), and "highest plus one" allocates a second bundle id and a second attempt number. This violates "same seed gives identical rows" (`test_runner_events`, `test_interleave`). The drift day replays `replace_team` (P345 "bumps the version").
  * Step 7 (audit) runs after the day commit. If the audit pauses, resume starts at `sim_position + 1`, so the pre-drift audit may never finish before the drift is applied, and for the last flush day there is no next day, so the audit that decides `complete` is never finished. Which store marks `done` is not stated.
  * `episodes.requests_issued` and `calls_made` and `audit_log` provider errors are written by the provider outside the day transaction; replays are cache hits, so real calls are undercounted and logical requests inflated (D202 reports logical requests per arm). An open day transaction plus other connections (promoter, workers) with `busy_timeout=5000` also invites lock conflicts.
  * Resume with arms at different `sim_position` (one arm paused mid-day), and whether a failed arm stops the others, are undefined. Scheduled human events (delayed overrides, confirmations) and arm D's weekly retrain state on a mid-week resume have no stated reconstruction.
* **Rationale & Recommendation:** State one commit protocol. For example: steps 2-5 form the day transaction; the attempt is its own state machine (the `running` row committed before any provider call; bundle creation idempotent per `run_id`; pointer rename last, or derive `ACTIVE` from the last `promoted` row with a reconciliation rule); audits are resumable units whose `audit_start` without `audit_complete` is completed before the next day; a pause stops all arms of the seed at the same day boundary; counters are recomputed from `calls`; pending events are rebuilt deterministically from `decisions`/`overrides`. Add a crash-between-rename-and-commit test.

### M2. An infrastructure pause or crash burns an attempt, contradicting the resume-identity tests; post-freeze failure path undefined - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness` (design), `egm-structural`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** P165, P166, P263, P282, P356 (`test_interleave`), P366 (`test_run_errors`); D99, D101, D217, D318
* **Discrepancy Description:** `ProviderPaused` mid-attempt marks the attempt `failed`, which counts toward `max_runs_per_episode` (6), consumes a gate-B block and resets the 2-week gap clock. `test_interleave` and D217-D218 require resume to give identical results to an uninterrupted run. On `codex_cli` (73-115 h, caps unobserved) pauses are likely, so wall-clock luck would decide how many of arm C's 6 attempts exist and change the verdict. It is not stated whether `--resume` accepts a `failed` episode, nor how `BudgetExceeded` (about 6% margin) is recovered after the tag: the ledger blocks `--reset` once an audit read completed, and the guard is bound to tag `prereg-v1`, so a lost seed has no deviation procedure and can silently drop n below `min_seeds`.
* **Rationale & Recommendation:** On `ProviderPaused`, leave the attempt `running` and continue it from cache (cached calls cost nothing); only a genuine error or `interrupted` burns an attempt. Define an explicit episode state machine (which states `--resume` accepts), state whether one failed arm stops the others, and define a documented deviation path (for example a bug-fix amendment with a listed tag set) and that the report lists deviations.

### M3. `score_set` returns a list but audits claim to store scores incrementally and resume from stored rows; errored-item semantics ambiguous - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P154, P162, P263, P282 (7), P355 (`test_audit_reader`); D203
* **Discrepancy Description:** `score_set` returns a list that "the caller inserts"; on `ProviderPaused` or `ScoringAborted` nothing is returned, so resume works only through the call cache, not "scores only the missing items" from stored rows. Step 7 also writes `audit_log`/`scores` incrementally, conflicting with "one day, one transaction". It is unstated whether an errored item (timeout, invalid after retry) is stored as a wrong row. If stored, the `UNIQUE` key blocks retry and the 2% abort condition re-triggers at once, leaving the seed stuck; if not stored, "completed read" is ambiguous. Whether "invalid" counts toward `error_abort_fraction` is unstated, as is the order of the ledger append versus the `audit_complete` row (two stores, no atomicity) and which one defines "completed".
* **Rationale & Recommendation:** Give `score_set` a per-batch persist callback (or have the exception carry partial rows). State that errored items are not stored, are retried on resume, and count wrong only when the read completes within the error limit. Name the single source of truth for "completed read" and add a test.

### M4. Stage 2 pilot is costed "stream scores only" but no flag disables audit step 7 - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** P282 (7), P284 ("about 510"), P314, P315
* **Discrepancy Description:** Stage 2 adds step 7 to the runner. The pilot command therefore schedules `audit_pre` and `audit_post` for A and B (about +600 calls), consumes dev audit sets and writes ledger entries that block `--reset`. The Stage 3 pilot budget (16,500) does include audits, so the two pilots are inconsistent.
* **Rationale & Recommendation:** Either include the audits in the Stage 2 budget or add a dev-only switch (for example `--set audit_size=0`, with `sets.py` behaviour for 0 stated) and say that dev-seed ledgers are separate or resettable.

### M5. The pass-probability figure is not what D218 claims and is undefined on the CLI path - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P288, P321, P115; D218
* **Discrepancy Description:** D218 promises "the simulated probability that this rule passes". P288 simulates only Pass Rule items 1 and 3 from per-seed C-minus-A differences; item 2 (pooled bootstrap) is omitted and C-minus-B is never modelled although items 1 and 3 need it. The number is an optimistic upper bound, so a result above 30% gives false comfort. The distribution family, PRNG seed and meaning of "better on a seed" are unspecified (`test_headline` demands determinism). On `codex_cli` the pilot is one dev seed and "mechanics only" (P321), so spread cannot be estimated, yet the probability is "computed" and recorded in `config/prereg.yaml` before the freeze.
* **Rationale & Recommendation:** Model C-minus-A and C-minus-B jointly and run the real Pass Rule function, or rename the figure "upper bound" in both documents. State the generator and seed. For the one-seed path, require at least 3 dev seeds or record "not estimable" with an explicit author decision.

### M6. The dataset is not pinned by the freeze - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P13, P14, P90, P91, P107, P172 (`--dataset` default); D16, D205, D253
* **Discrepancy Description:** D16 says the whole repository is frozen at `prereg-v1`, but `data/tickets.jsonl`, `data/raw/` and `data/sets/` are git-ignored, and the dataset hash lives only in `docs/research/STAGE0.md`, the sets manifest (compared against itself) and `episodes.dataset_hash`. A rebuilt or re-fetched dataset (Bugzilla mutates) silently changes the stream and every primary audit set. The guard never compares a hash. The default `--dataset` path is never stated and the Stage 4 command omits it. The guard also does not block `--provider fake` or `--fake-accuracy` on seeds 1-5. Separately, Stage 0 never checks that the post-cap dataset is large enough: primary audit blocks need 5 x 300 = 1,500, plus 480 + 160 + 6 x 120 per seed from the remainder (at least about 2,860 usable tickets), while Q4 only requires 4,000 pre-cap bugs and 6 areas of 300.
* **Rationale & Recommendation:** Add `dataset_sha256` (and policy/roster hashes) to `config/prereg.yaml`; have the runner and `sets.py` verify them for primary seeds; state the default `--dataset`; refuse `--provider fake` and `--fake-accuracy` on primary seeds; add a post-cap total (about 2,860 plus margin) to Q4 and the Stage 0 exit.

### M7. The audit "once per arm and seed" and no-reset guarantee is bypassable - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-comprehension`, `egm-structural`
* **Affected Scope:** P14, P172, P176, P263, P321, P327; D203, D205
* **Discrepancy Description:** The ledger and `--reset` refusal are scoped to `runs/<experiment_id>/`. A fresh `--experiment-id` (not listed as an override flag), or a manually deleted episode root, reopens every audit read with the same seeds and tickets but a fresh cache and fresh model noise, so a result could be re-rolled until it passes. It is unstated whether the audit reader consults the ledger or only the DB `audit_log`/`scores` that a deleted root takes with it. The Stage 4 command ("no other flag") requires `--experiment-id X` whose value is never given and conflicts with `--resume`. The guard's override list omits `--fake-accuracy`, `--provider fake`, `--arms`, `--reset` and `--inject-adversarial`.
* **Rationale & Recommendation:** Pin the headline `experiment_id` in `config/prereg.yaml` and refuse any other for primary seeds. Put the ledger at a fixed path (for example `runs/audit_ledger.jsonl`), make the audit reader and episode creation check it, and refuse a fresh episode for an (arm, seed) with a ledger entry. For primary seeds refuse every flag except `--resume`.

### M8. Provider, classifier and scoring contracts leave decisions to the implementer - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P132, P134, P139, P147-P148, P154, P163, P170; D222
* **Discrepancy Description:**
  * `ClassifyContext` has no `caller`, yet `ModelRequest.caller` drives budget charging, `calls.caller` (NOT NULL) and the kill rule; `run_id` separates gate from triage but not audit from triage.
  * No constructor or signature binds `triage/core.py` to a candidate prompt (not a bundle) versus ACTIVE, nor sets `prompt_ref='<run_id>:cN'`; `score_set` takes both a provider and a classifier.
  * `propose(...)` has no `episode_id` though `ModelRequest` requires it and `CallBudget.charge` takes it.
  * The triage `json_schema` (passed via `--output-schema` and part of the request hash) is not given; who sets `calls.status='invalid'` on an append-only table is unstated.
  * `score_item(truth, ...)` never defines `truth` (message id, `policy_version`, `is_chatter`, true area, priority, owner) and lacks fields needed for a `scores` row; `current_labels(team)` takes only a team yet must read the DB.
  * `ChatAdapter.poll_overrides` yields only `OverrideEvent`, though the human model also produces confirmations and resolutions.
* **Rationale & Recommendation:** Add these signatures, `caller`, the core's constructor, the triage schema (stating the provider validates it) and the `propose` episode-id rule to plan section 4.

### M9. The global audit pool for primary seeds is under-specified, and dev draws can overlap primary audit tickets - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P34, P107; D199, D205
* **Discrepancy Description:** Not stated: the seed-to-block mapping and pre/post order; whether "the remainder" excludes all five seeds' audit blocks or only the current seed's; how `sets.py` recognises "primary"; behaviour after scale-down to 4 seeds or with the pre-drift audit dropped. Dev seeds draw from the whole dataset, so dev tickets can coincide with primary audit tickets, and the author reads dev pilot candidates, which leaks primary audit text. The near-duplicate check on audit sets does not say which vectorizer fit it uses or whether a violation causes a redraw.
* **Rationale & Recommendation:** State the block formula (for example pre = block 2(s-1), post = 2(s-1)+1, independent of `--seeds`), exclude all primary audit blocks from every other draw including dev, fix the dedup vectorizer corpus, and add the cases to `test_sets`.

### M10. "Owner in `team.yaml` at that time" cannot be computed from the single current file - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`, `egm-zoom-out`, `egm-structural`
* **Affected Scope:** P264 (`derive_labels`), authority `apply` rule; D127, D190, D194
* **Discrepancy Description:** After the drift `team.yaml` is replaced wholesale. Label eligibility and the authority rule for overrides made before the drift but derived after it (for example by `eve`, owner of retired `ui-chrome`) would read v2 owners, and scored owner truth needs the posting version's roster. The effect is limited (only `ui-chrome` changes owner) but a developer must invent how to read history.
* **Rationale & Recommendation:** Choose `data/team_v<N>.yaml` by override or resolution time versus drift time, or record owner-at-time on `overrides`; or state that the deriver uses the current file and that this is harmless.

### M11. Modules and commands the text relies on have no stated behaviour, interface or test - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-implementation-readiness`, `egm-structural`, `egm-comprehension`
* **Affected Scope:** P283, P288, P292, P305, P319, P327, P380, P19, P61, P172
* **Discrepancy Description:** `experiment/headline.py` has no CLI, inputs (three arm DBs per seed plus the ledger), definition of a "complete seed", output location, or `prereg.yaml` key names for pilot effect, spread and pass probability, yet Stage 4 says "run `headline.py`". `experiment/report.py` has no test row. `sim/tickets.py` and `ownership/team.py` are listed with no behaviour or tests. `config.py` precedence among `prereg.yaml`, `experiment.yaml`, `providers.yaml`, `--profile`, `--set` and dedicated flags is undefined (for example `small` overrides `weeks`, `drift_week` and `audit_size` that `prereg.yaml` owns, breaking "keys unique across files"; `pre_level_weeks` 4 exceeds `small` `drift_week` 3; unknown `--set` key). Coverage "per directory" (P380) cannot be produced by `--cov=rsi --cov-branch` alone.
* **Rationale & Recommendation:** Add a CLI line, I/O and output file for `headline.py`, a test for `report.py`, one-paragraph specs for `sim/tickets.py`, `ownership/team.py`, `config.py` with a stated precedence, and a workable coverage command.

### M12. The Q2 three-vote fallback has no spec and its caps are inconsistent - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P81, P284, P286; D251
* **Discrepancy Description:** The Q2 fail path triggers a three-vote majority with no vote or tie rule, parameter, module or test, and its `repeat_index` use may collide with the invalid-JSON retry at `repeat_index + 1`. `cap_calls_arm_c` is raised by 1,800, but that is a per-seed figure over three arms (+600 each); `cap_calls_arm_ab` (900) is not raised, so A and B would hit `BudgetExceeded` (812 + 600 > 900) and fail the episode.
* **Rationale & Recommendation:** Either specify the voting (module, rule, tie, test, per-arm caps) or state that this path needs a plan amendment before use.

### M13. Candidate-copy check input source disagrees between design and plan - Severity: Major
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** D130, D226; P172, P276, P360, P367
* **Discrepancy Description:** D130 says the promoter reads stream `messages` text; D226 says the check uses the first `example_chars` of the messages in the run's optimizer input. Injected adversarial rows (P172) exist only in the input file, so `test_adversarial` can only pass if `checks.py` reads `inputs/<run_id>/optimizer_input.jsonl`. `--inject-adversarial` rows also have no `label` row, so writing them to `label_uses` would violate the foreign key with `foreign_keys=ON`.
* **Rationale & Recommendation:** Fix D130, give `checks.py` and `gate.py` signatures, state that injected rows are excluded from `label_uses`, and give their `label_id` and fixed wrong predicted values.

---

## Nits (grouped)

**Wording or small undefined behaviours**
* Trigger count (P276, P282; D99): labels outside the newest 100 never get a `label_uses` row, so they stay "new" forever and keep satisfying the trigger after halted or failed attempts. Count only the newest `input_max_labels` or mark overflow consumed.
* Prompt split (P132, P343): splitting at the last line exactly equal to `Message:` falls inside the ticket if ticket text contains such a line; split the template before substitution and add a ticket-text case to `test_prompt`.
* Scripted human (P104, P108, P109; D175): `fay` owns no area, so "a person who is not the owner, moving it to an area that person owns" has no target (this changes realised `p_reassign`); the owner of a retired area for a pre-drift ticket corrected after the drift is undefined; P109 says "rank 3 or 4" while P108 and D175 say "rank 2 or higher"; a `context_changed` second override removing label eligibility is not noted in the label-yield estimate.
* Error table (P165-P166, P366): `BudgetExceeded` is episode `failed` for triage and scoring, but `test_run_errors` expects an attempt outcome and a `promotions` row; gate-scoring behaviour on `ProviderPaused` is not given; whether a provider retry is a second budget charge is unstated.
* Scale-down (P286): step 1 ("drop the pre-drift audit") has no parameter or flag; seed 5 becoming a dev seed after dropping to 4 primary seeds is unstated while P14 and D205 fix seeds 1-5.
* Q6 (D171, D255; P298, P301): the 100-label ceiling is only reported, not thresholded, although the loop sees about 100 labels; a `fail` cannot be separated from low headroom at that size. Gate or acknowledge it in the underpower statement.
* Flush days (D99, D200, P106): used before defined; whether they post new messages is unstated; arm D's `prompt_ref` week for flush days and audits is not given.
* Oracle-label count (D201): "oracle labels consumed per arm" is undefined (distinct gate message ids versus gate calls); the gate's "gain" is implicitly joint accuracy and never stated.
* Verdict wording (D58, D201, D210): C-versus-B uses oracle gate labels that B never sees, so a `pass` means "the gated loop beats untuned retrieval"; the research question wording should match. C-failed seeds are excluded from n, which could bias toward C if failures are C-specific; report the count prominently.
* Reads/writes table (D123-D132): promoter checks need retired area names and the run's optimizer input file; optimizer input builder needs `team.yaml`; the hidden policy "only simulator and scoring read it" conflicts with the promoter's read; P282 (2) says the runner writes `messages` while D124 says the triage service does.
* Q2 fallback and `baseline_sha256`: nothing compares `baseline_sha256` in `prereg.yaml` to `prompts/baseline.md` at run time; `init_bundle()` is the natural place.
* Resume bookkeeping (P263, P282): "ledger" and `audit_complete` are two stores (see M3); `Stage 0 exit` requires Q3 pass although Q3 depends on later pilots (D246, D252).

**Packaging and naming**
* `dspy` is "only if `dspy_codex` is chosen" (P11) but Stage 0 spikes (P298) exercise both paths; clarify what Stage 1's `pyproject.toml` edit removes.
* `STAGE0_codex_findings.md:41` names `spikes/dspy_engine_probe.py`; the plan lists `spikes/provider_probe.py` and `spikes/dspy_gepa_probe.py`. The DSPy stub engine class has no home file.
* `mypy src` at every stage exit fails on untyped sklearn and `jsonschema` imports without `ignore_missing_imports`; `uv run` may rewrite `uv.lock` and dirty the tree, tripping the freeze guard (use `--locked`); `pyproject.toml` contents (backend, pytest paths, ruff) not given.
* `runs/KILL` is repo-root-relative (P170) and `test_kill` has no way to avoid the real path. Duplicate concurrent requests have no stated `INSERT OR IGNORE` behaviour.
* Stage 2 modifies `config/prereg.yaml` (P314) with no stated reason; candidate ids `c1`-`c3` are not mapped to variants `minimal`, `by_area`, `contrast`; the sentence-splitter for retired-area checks appears only under the Report bullet (P292, D226), and whole-word versus substring matching is unstated; `replace_team` "bumps the version" is ambiguous; the issue record JSON has no `title` field though a title is described; `test_checks` "Shell Integration" case is vacuous.
* D123 says the promoter reads stream `messages` text although the input file already holds the `excerpt`.

**Scope (YAGNI, optional)**
* D175 says ownership machinery affects the verdict only through label eligibility; contested, peer, second-override and confirm-expiry draws account for 6 of 13 `human.py` purposes and a large share of tests. Acceptable under goal G2; if scope pressure appears, defer `second` and `confirm` to a later amendment.

---

## Is the experiment's verdict meaningful?

Yes, provided M2, M5, M6 and M7 are closed. The Pass Rule is internally coherent: paired items, disjoint audit sets across seeds, an intersection of tests, integer seed-fraction arithmetic and `not_testable` below 4 seeds. Two limits are already acknowledged in the design: arm C is gated on policy-true oracle labels that B and D never get, and B is an untuned retrieval baseline. The threats to meaning are not in the rule but around it: pauses changing arm C's attempt count (M2), audit reads re-rollable under a new experiment id and an unpinned dataset (M6, M7), and a pre-freeze power estimate that is optimistic or undefined on the CLI path (M5).

## Overall verdict: NOT READY

Two blockers (B1, B2) make the Stage 0 exit and the Stage 3 exit unreachable as written; both have one-line fixes. After those, Stages 0 to 4 are buildable except where the resume, audit and freeze interactions (M1 to M3, M6, M7) force a developer to guess. Fix B1, B2, M1, M2 and M3 first, since Stage 1's resume tests and Stage 3's run-error tests cannot be written unambiguously without them.
