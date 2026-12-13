# Goldfish Review Report (Round 4)

**Target:** `/home/shrinet82/projects/RSI/design.md` (Draft 4, cited `D:`) and `/home/shrinet82/projects/RSI/implementation_plan.md` (Draft 4, cited `P:`), reviewed as one set. Context: `/home/shrinet82/projects/RSI/docs/research/STAGE0_codex_findings.md` (cited `F:`).

**Method:** five fresh reviewers, no prior findings, no GoldfishContext. Findings are deduplicated. Line numbers are those the reviewers cited; spot-check before editing.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-implementation-readiness` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |

## Verdict: NOT READY

Counts: **2 Blockers, 24 Majors, 27 Nits.**

The experiment idea and the arithmetic hold. Reviewers independently re-derived the call budget (484 per run, 3,576, 5,500, 28,900, cap 4,100), the gate power figures (62% / 25% / 5% / 26%), the gate test cases, ceil(0.8n)=4 for n=4 and n=5, and the label-yield figures, and found them consistent. Stage 3 cannot be built until Blocker 1 is fixed. Stage 1 cannot be built inside its own file allowlist until Blocker 2 is fixed.

**Nature of the blockers:** both are small, local fixes (a missing DDL column and a file created one stage too late). They are not design flaws. The larger remaining risks are the Majors on freeze scope and comparison fairness (Majors 1, 14, 15, 16), and these are design-level, not gaps.

---

## Blockers

### B1. `scores` UNIQUE key cannot store paired gate scores - Severity: Blocker
* **Reviewer Lens:** all five (`egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`)
* **Affected Scope:** P:210-218 (DDL), P:335 (`test_gate`), P:262, P:293-294; D:171, D:225-226
* **Discrepancy Description:** `UNIQUE (kind, set_name, message_id)` has no column for which prompt was scored. Gate A scores the incumbent and up to 3 candidates on the same `gate_a_v<n>` items, and the same set is reused across runs in a policy version. Gate B scores the winner and the incumbent on the same `gate_b_<run_id>` items. Every second row for a message violates the key. `prompt_bundle NOT NULL` does not help because candidates (`c1..c3`) are not bundles until promotion, and there is no `candidate_id` column. The table is append-only, so rows cannot be updated around this. `schema.sql` is created in Stage 1 and is not in Stage 3's modified list, so the allowlist blocks a late fix. The "incumbent's gate A score is reused" rule (D:225) also has no stored row to find after a promotion. `test_gate`, `test_promote` and `test_arm_c_smoke` cannot pass as written.
* **Rationale & Recommendation:** Add a prompt-identity column (for example `prompt_ref`: bundle id, `<run_id>:cN`, or a prompt hash), include it in the UNIQUE key, and define what `prompt_bundle` holds for a candidate (NULL or the candidate id). State how an incumbent's score is looked up after promotion. Add a `test_db` case that inserts two prompts' rows for one message. Fix in Stage 1's `schema.sql`.

### B2. Stage 1 needs `config/prereg.yaml`, which Stage 2 creates - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-comprehension` (the last three rated it Major; kept at Blocker because the plan declares its file lists exact and enforces an allowlist, P:8)
* **Affected Scope:** P:17-29 (File column), P:91, P:151, P:279-282 (Stage 1 files), P:283, P:287 (Stage 2 creates `prereg.yaml`)
* **Discrepancy Description:** `weeks`, `drift_week`, `audit_size`, `seeds_primary`, `min_seeds` and the bootstrap keys are keyed to `config/prereg.yaml`. Stage 1's `config.py`, `sim/sets.py` (draws audit sets of `audit_size`), and the runner CLI defaults and `--set` refusal logic all need them, and Stage 1 may create only `experiment.yaml`, `gate.yaml`, `providers.yaml`. The Stage 1 smoke command only works through overrides. Stage 1 cannot be built without breaking the plan's own allowlist.
* **Rationale & Recommendation:** Create a draft `config/prereg.yaml` in Stage 1 (Stage 2 then "modifies" it), or move these keys to `experiment.yaml` until the freeze. State how `--set` routes a key to its file (P:17 says keys are unique) and how the refusal detects the `prereg-v1` tag.

---

## Majors

### M1. Freeze scope is narrower than what produces the verdict - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** P:151, P:295, P:299-302, P:354; D:16, D:208, D:216, D:321-322
* **Discrepancy Description:** Tag `prereg-v1` covers only `prereg.yaml`, `stats.py`, `headline.py`, and the runner refuses `--set` only for verdict keys. Keys that decide whether arm C can ever win stay editable at the headline run: `fewshot_k`, `p_*`, `trigger_*`, all `gate.*`, `model`, `reasoning_effort`, `provider`, the proposer templates, `baseline.md`, `forbidden_terms`, and the policy and team files. The metrics, audit reader, runner and gate are also unfrozen. P:301 ("no source change after the tag") contradicts P:295, and Stage 4 "Modified: none" is a convention, not a check. D:321 says the experiment "follows `prereg.yaml` exactly" but prereg does not contain these settings.
* **Rationale & Recommendation:** Tag the whole tree. Have the runner refuse to start primary seeds unless HEAD equals the tagged commit and the tree is clean, or refuse any `--set` on primary seeds except in an explicitly labeled sensitivity run. Alternatively record hashes of all config and prompt files in `prereg.yaml` and check them. Start Stage 4 with a `git diff prereg-v1` check. `git_commit` per episode is already recorded; compare it to the frozen one.

### M2. Verdict-parameter lists differ between documents, and D never states several values - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** D:16, D:208, D:216; P:17-29, P:114, P:294
* **Discrepancy Description:** D:16 and D:208 say verdict parameters are "fixed in this document" (8 keys), but D gives values only for `pass_mean_gain`, `pass_alpha`, `pass_seed_fraction`, `min_seeds` and n=5. It never states `weeks`=16, `drift_week`=8 or `audit_size`=150. P marks 10 keys as V (adds `bootstrap_resamples`, `bootstrap_seed`) and also freezes the baseline hash, which is not in the table. P:17 says the design wins on conflict, but D is silent.
* **Rationale & Recommendation:** Make `prereg.yaml` the single owner of verdict values and the V list. Have D and P reference it, restating the list identically.

### M3. Pass Rule audit timing contradicts the audit read - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** D:208 vs D:198, D:201; P:257
* **Discrepancy Description:** The Pass Rule uses "each arm's active prompt at the end of the final week". The post-drift audit is read at the end of the final day, after `flush_days`, and step 6 can start (and promote) an improvement run on a flush day. Arms B and D have no "active prompt" in this sense (B is baseline plus retrieval, D is a classifier).
* **Rationale & Recommendation:** Define the verdict subject as whatever each arm uses at the audit read, and say whether improvement runs are allowed on flush days. Align both documents.

### M4. Which day each ticket and chatter message is posted on is unspecified - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** P:34, P:90-91, P:257, P:320; D:22, D:173, D:198
* **Discrepancy Description:** Only the within-day time offset is defined. How 30 tickets and 2 chatter lines per week map to days (weekends, per-day counts, chatter line choice) is not stated. `test_runner_events` ("posted the previous Sunday"), "same seed gives identical rows" and the drift Monday boundary depend on it.
* **Rationale & Recommendation:** Add a deterministic seeded rule, for example uniform over the 7 days, including the chatter day and line selection.

### M5. On the DSPy path the model is never shown the output keys - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** P:100, P:116-117, P:136; D:248 (Q1); F (120/120 result was parsed through DSPy's adapter, which adds schema text)
* **Discrepancy Description:** The prompt contract says "matches the given schema" but P:117 says the DSPy path has no server-side schema and validates locally only. P:136 builds `Request` from `system` and `user` only, so the rendered prompt never names `is_ticket`, `area`, `priority`. The CLI path gets them through `--output-schema`. The proposer's `{"text": ...}` schema has the same gap. This puts Q1's 97% valid-JSON threshold at risk by construction, and Q1 requires "the plan's own code", which would not add the schema.
* **Rationale & Recommendation:** Put the JSON shape in a fixed, non-editable line of the template, or state that the provider appends it, and say which. Fix before the baseline is frozen.

### M6. `forbidden_terms` collides with the dataset and its matching rule is unstated - Severity: Major
* **Reviewer Lens:** all five
* **Affected Scope:** P:60, P:87; D:224
* **Discrepancy Description:** Terms (`shell`, `bash`, `python`, `rm -`, ...) are case-insensitive, but substring vs word matching is not stated (D:224 says "word"). Area `system` includes the component "Shell Integration" and the prompt shows area descriptions, so legitimate candidate text for `system` is rejected. Substring `rm -` also hits ordinary words. This feeds `no_valid_candidate` and the gate-too-weak risk (R13) and can bias arm C.
* **Rationale & Recommendation:** Use word-boundary matching, drop or qualify `shell`, add a test that the area descriptions themselves pass the check. Consider cutting the checks to length plus retired-area names, since on simulated public data the list has limited safety value and cannot separate benign from injected rules (D:303 concedes this).

### M7. Cross-stage dependencies violate the plan's own allowlist - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-zoom-out`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P:8, P:11, P:272-275, P:279-280, P:287, P:320; D:244, D:248
* **Discrepancy Description:**
  * `tests/stage1/test_runner_events.py` asserts the day order "drift, post, human, sweep, labels, run, audit", but audit lands in Stage 2 and the run step in Stage 3, and later Modified lists do not include that test.
  * Stage 0's `dataset.py` needs `near_dup_cosine` (Stage 1 `experiment.yaml`), `learnability.py` needs `sim/policy.py` (Stage 1), and `provider_probe.py` needs `config/providers.yaml` (Stage 1).
  * Q1 and the Stage 0 exit require "parsed by the plan's own code" (D:248), but providers, parsers and `baseline.md` do not exist until Stage 1, and the spike's prompt and schema are unspecified.
  * `test_architecture`'s optimizer-import clause is listed at Stage 1 and again as modified in Stage 3 (P:294, P:322), while `rsi.optimizer` arrives in Stage 3.
* **Rationale & Recommendation:** Split the day-order test (steps 1-5 in Stage 1, add run and audit in Stages 3 and 2, listing the amendment), say the Stage 1 architecture test tolerates a missing package, give Stage 0 spike-local constants or default arguments, and reword Q1 to use the spike's own `jsonschema` parser with a stand-in prompt, re-verified with real code in Stage 1 or the Stage 2 pilot.

### M8. Tests and smoke runs depend on data that is not committed or sized for them - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`, `egm-design`
* **Affected Scope:** P:13, P:91, P:151, P:272, P:281-283, P:291, P:295, P:311-312, P:323, P:342-343
* **Discrepancy Description:**
  * The only committed data is a 30-record fixture, but one seed's disjoint sets need about 1,240 tickets at default sizes. `test_sets`, the smoke commands and `test_runner_events` cannot run on it, and `data/tickets.jsonl` and `data/sets/` are git-ignored with no step generating `data/sets/`. No size overrides or fixture composition are specified (`test_policy` needs moved, unlisted and all severity values).
  * `data/sets/<seed>/` is keyed by seed only. A smoke run with `--weeks 2 --seed 1` can write into primary seed 1's directory. The headline may reuse stale or differently sized sets, or regenerate and change the draw order. This threatens audit disjointness.
  * Smoke commands use primary seed 1 with overridden `weeks`, which collides with the post-tag override refusal (P:151).
* **Rationale & Recommendation:** Say which tests use the real dataset and which shrink sizes via `--set` (give the values). Key set directories by a parameter hash or write a verified `manifest.json`, and say whether `sets.py` regenerates or fails on mismatch. Use dev seeds 101/102 in smoke commands. Specify what `sets.py` does when the dataset is too small.

### M9. Writer/reader matrix disagrees between D and P - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`, `egm-design`, `egm-implementation-readiness`, `egm-zoom-out`
* **Affected Scope:** D:89, D:123-131, D:146 (diagram), D:227; P:141, P:148, P:155, P:203, P:251, P:257, P:279, P:320
* **Discrepancy Description:**
  * `messages`: D:123 and P:257 say the runner or simulator writes it; P:279 says `triage/service.py` stores it; D:89 says "the bot stores".
  * Optimizer input file: D:123 says the runner, the D:146 diagram says the label deriver, P:251 says `ownership/optimizer_input.py` called by the runner.
  * Outcome rows: D:227 says the runner stores the outcome in all cases, but `promotions` is the promoter's table (D:129), and nobody is named for a run that fails before the promoter (proposer failure, P:141). `from_bundle` is NOT NULL.
  * Provider errors go to `audit_log` (P:141), `CallBudget` updates `episodes` counters (P:148), and `init_bundle` writes an `audit_log` row (P:320). D:123-131 authorizes none of these writers.
  * P:155 says the runner writes nothing else into these paths, yet it writes `inputs/<run_id>/`.
* **Rationale & Recommendation:** Publish one authoritative writer/reader table and reconcile the Stage 1 file descriptions and the architecture test with it.

### M10. Optimizer interface is incomplete, and "optimizer wrapper" does not exist - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-design`, `egm-comprehension`
* **Affected Scope:** D:113, D:119, D:157-158, D:220, D:304; P:146, P:149, P:253, P:293-294, P:321, P:332
* **Discrepancy Description:** `KillRefused` is raised by "the optimizer wrapper, the batch loop and the promoter" (P:146) but no wrapper or batch-loop file is listed. Stage 1's `test_kill_flag` tests that the wrapper raises it, while Stage 3 `propose` says the raise happens in `propose`. The `propose(...)` signature (D:220) lacks the provider handle, run id and quarantine directory it needs (D:119 and R6 say it receives a provider handle; P:253's read set omits it). `rsi.optimizer` may import only stdlib, `interfaces` and `kill`, which conflicts with D:220's claim that DSPy GEPA is a drop-in, and does not bound it to "text files and a provider handle" (D:304).
* **Rationale & Recommendation:** Give the exact signature, name the module and class that raise `KillRefused`, say a DSPy proposer must live outside `rsi.optimizer`, or reduce the Stage 1 test to `kill.is_killed()`.

### M11. No owner for row scoring, the scoring entry point, or `Classifier` context - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** D:123, D:129, D:131, D:170-171; P:130, P:136-146, P:218, P:257, P:265, P:287-288, P:318
* **Discrepancy Description:** Three components write `scores` (runner for stream, promoter for gate, audit reader for audit) and must compute `area_ok`, `priority_ok`, `joint_ok`, `false_positive`, `needs_human` identically, but no shared module is named (`experiment/metrics.py` is Stage 2 and only aggregates, while Stage 1 tests already need the function). No `score_set(prompt_source, items, caller, ...)` entry point or error behaviour is defined; gate and audit differ from triage on retry. `Classifier.classify(..., context)` leaves `context` undefined. Arm B ownership is unclear (`arms/few_shot.py` vs `service.py` "examples injection", and whether it reuses the core retry and `needs_human` code).
* **Rationale & Recommendation:** Name one module (for example `sim/scoring.py`) in Stage 1 that all three writers call, define a `ClassifyContext` dataclass and the scoring entry point, and state arm B's composition.

### M12. The R5 adversarial pilot has no injection path - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`
* **Affected Scope:** P:70-71, P:293-295, P:340; D:303
* **Discrepancy Description:** The Stage 3 pilot "uses adversarial tickets as correction rows" and is called the R5 evidence, but no runner flag, hook or record schema for `data/adversarial_tickets.jsonl` exists, and `runner.py` is modified only for arm C and the improvement-run step. `test_adversarial` can inject directly but the pilot cannot.
* **Rationale & Recommendation:** Define the record schema and the injection path (for example `--inject-adversarial` or a function in `optimizer_input.py`), or run it as a spike script.

### M13. Candidate checks are incomplete and can deadlock after drift - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-comprehension`, `egm-design`
* **Affected Scope:** D:107, D:220, D:224; P:60, P:116, P:118, P:263, P:333-334
* **Discrepancy Description:**
  * `test_assemble` says a candidate containing `{{TICKET}}` or the markers "is rejected by the checks", but the check list (D:224) omits placeholders, markers, `"""` and a line exactly `Message:`. Without the rejection, `{{..}}` is substituted by the single-pass render and `"""` or `Message:` breaks the data boundary and the system/user split.
  * After the drift a learned incumbent contains a retired area name. Any candidate that keeps it is dropped, so only a full scrub passes, and the fake proposer (incumbent plus one sentence) always fails. The design calls this a "measured failure mode" but it is partly an artifact of the check. The retired-name source is also unnamed (for example `team_v1` minus current areas).
  * The copy-check scope disagrees: D:224 says "any stream message the optimizer could have seen", P:334 tests the first 300 characters of messages in the input file.
* **Rationale & Recommendation:** Add the missing rejections and name `checks.py` as owner. Apply the retired-name check only to added or changed sentences, or instruct the rewriter to scrub, and report the check's effect. Define one copy-check scope.

### M14. The drift is not "visible only through corrections" - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-design`
* **Affected Scope:** D:107, D:163, D:168; P:87-89, P:116
* **Discrepancy Description:** `{{AREAS}}` is rebuilt from `team.yaml` at run time, so frozen arm A also gets `tabs-toolbars` and `theme-menus`, with component names in their descriptions. Only one hidden component per new area is learnable from corrections, plus priority. Much of the post-drift C-minus-A effect is therefore not a drift effect, and the +4 threshold is likely harder than D implies. D:163 and the "a prompt can learn it" rationale are wrong as written. Also, a v1 ticket corrected after the drift refers to a retired area (P:92) and the file that defines its owner is not stated.
* **Rationale & Recommendation:** State this honestly in D, or hide the new areas' descriptions from all arms, or reconsider what the drift tests. Re-check Q6b against it.

### M15. Pilots cannot supply the calibration they are credited with - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** P:93, P:259, P:289, P:295; D:216
* **Discrepancy Description:** The Stage 3 pilot is one dev seed, 8 weeks, drift at week 6 (about 14 v2 labels, trigger needs 15 labels plus a 2-week gap), yet it writes an "effect and variance estimate" into `prereg.yaml`. One seed has no between-seed variance. The P:93 rule "if fewer than 4 runs per episode occur, lower `trigger_min_labels`" is mechanically true for an 8-week pilot (3-run budget) and so cannot be evaluated.
* **Rationale & Recommendation:** Run at the headline geometry (16 weeks, drift week 8) on at least 3 dev seeds (cheap on the DSPy path through the cache), or say the pilot checks mechanics only. Define the 4-run rule on a 16-week extrapolation.

### M16. Pass Rule comparison validity: staleness confound and oracle-label asymmetry - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** D:107, D:172, D:196-199; P:91, P:239, P:330
* **Discrepancy Description:** At the drift B, C and D drop 100% of version-1 labels although only `ui-chrome` changed. C keeps its learned text, so B and D restart from zero, and part of C-minus-B comes from B discarding still-valid labels. Separately, C's promoter selects on policy-true labels (80 per version plus 120 per run, about 600 or more per episode) while B and D get about 50-60 noisy corrections. The information goes into selection only, but the cost is "reported", not controlled.
* **Rationale & Recommendation:** Define staleness semantically (a label is current if its `final_area` still exists in the current `team.yaml` and priority mapping is unchanged), or state the asymmetry in the Pass Rule and RESULTS. Report oracle labels consumed per arm beside every C-minus-B figure.

### M17. Pass Rule outcome space and seed bookkeeping are underspecified - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** D:206-216, D:226-228, D:311; P:258, P:262, P:341
* **Discrepancy Description:**
  * The gate accepts a true +4 only about 25% of the time, so many runs will not promote, C will equal A, and the rule returns "fail". That cannot be told from "gate too strict" or "underpowered". `test_power` covers the gate in isolation, not end-to-end pass probability.
  * The bootstrap resamples items within seed and treats the seed-specific learned prompts as fixed, so between-seed variance is outside the p-value. Under the null, P(at least 4 of 5 seeds win) is about 19%. Audit tickets drawn from one shared pool can overlap across seeds while the pooled bootstrap treats them as independent.
  * "Completed seed" is undefined. A seed where C hit `BudgetExceeded` or never resumed could be silently dropped, biasing the verdict.
* **Rationale & Recommendation:** Preregister pass / fail-with-evidence (CI for C-minus-A excludes +4) / inconclusive, and report effect sizes and CIs for C-minus-A and C-minus-B. Compute an end-to-end pass probability before the freeze. Add a seed-level resample or state that inference is conditional on these 5 seeds, and make audit sets disjoint across seeds or state the overlap as a limit. Freeze a "completed seed" definition (for example A, B and C all `done` with full `audit_post`; otherwise C counts as not better) and add `test_headline` cases.

### M18. Run-counting semantics for failed or halted runs are undefined - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** D:99; P:37, P:91, P:257, P:339
* **Discrepancy Description:** Not stated: whether a `failed` or `halted` run counts toward `max_runs_per_episode`, whether it resets the `trigger_min_gap_weeks` clock ("since the last run"), how `<n>` in `r_<episode>_<n>` is assigned, and whether a failed run consumes gate-B block `k` (the pool has exactly 6 blocks and the cap is 6). N3 below also notes that surplus labels beyond `input_max_labels` never get `label_uses` and keep re-triggering.
* **Rationale & Recommendation:** State all rules. Suggested: `n` is an attempt counter, all attempts count toward the cap, block `k` is taken by attempt `k`, the gap clock runs from the last attempt's start. Add `test_trigger` cases. Derive `gate_b_pool` from `max_runs_per_episode` instead of a hard-coded 6.

### M19. Resume and reset semantics undefined, and a reset re-enables audit reads - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** D:201; P:151, P:155, P:222, P:329
* **Discrepancy Description:** `--resume` and `episodes.sim_position` are mentioned, but granularity (mid-day vs day boundary), partial days, `running` runs and half-finished audits are not defined. Two models are plausible (replay from cache vs continue from a partial DB). The once-only audit read is tracked in the per-arm DB (`audit_log`), and "resetting an episode deletes" that root, so a reset re-opens audit reads, including for primary seeds. There is no global ledger.
* **Rationale & Recommendation:** Pick one resume model, define `sim_position` and mid-run crash behavior, forbid reset of primary roots once any audit read happened, and test it.

### M20. Real-provider error signatures and mapping undefined - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** P:127, P:136-146, P:274, P:315-316; R12
* **Discrepancy Description:** Tests use stubs, but the real signatures for `login_expired` and `usage_cap` (CLI exit codes or stderr, DSPy HTTP status or exceptions) are not stated. The DSPy mapping covers only auth errors and timeouts, not HTTP 429 and 5xx, which are the actual `usage_cap` signals. A transient 429 is not distinguished from a cap, and `resume_after` has no source. The CLI event allowlist is also at the event-type level while the real `--json` stream wraps items in `item.started` and `item.completed`.
* **Rationale & Recommendation:** Have Stage 0 record the real signatures and define the mapping table before Stage 1. State the allowlist at item-type level.

### M21. Test-matrix gaps - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** P:137-146, P:266, P:287, P:151, P:322, P:332-338; D:201, D:315
* **Discrepancy Description:** No test for: gate over-2% errors leading to run `failed`, proposer invalid output then one retry then `failed`, `BudgetExceeded` mid-run, `ProviderPaused` mid-run (run `failed` plus episode `paused`), audit pause on more than 2% errors, the verdict-key refusal, `--set` / `--resume` / `--fake-accuracy`, `report.py` and `config.py`. Audit-set isolation underpins the verdict but `test_architecture` checks only `team.yaml` writes, `prompts/` writes and optimizer imports, with no detection method defined. "Optimizer writes only quarantine" has no tree-diff test.
* **Rationale & Recommendation:** Add the missing cases (for example a `test_run_errors`), a static scan that only `experiment/audit_reader.py` and `sets.py` reference `audit_*.jsonl`, and the tree-diff test.

### M22. Arm B retrieval parameters and arm D edge case unspecified - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** D:39, D:202; P:52, P:76, P:264-265
* **Discrepancy Description:** Arm B (the key comparator for "C beats B") gives only "highest TF-IDF cosine": no vectorizer settings (n-grams, `sublinear_tf`, `min_df`), no IDF fit corpus (current labels or the whole dataset), no tie-break, and no behavior with zero labels (empty `{{EXAMPLES}}`). Arm D with zero current labels (start, or right after the drift) has an undefined area ("majority answer" at P:52 vs "most common current-label area and P3" at P:264). D:39 says arm D is "trained on the same corrections", which is not literally true since each arm's corrections come from its own errors.
* **Rationale & Recommendation:** Specify B's vectorizer, fit corpus, tie-break (for example label id) and zero-label behavior, give D a fallback, and reword D:39.

### M23. Ownership rule wording has undefined terms - Severity: Major
* **Reviewer Lens:** `egm-comprehension`
* **Affected Scope:** D:173, D:185, D:190, D:192; P:49, P:92
* **Discrepancy Description:** D:192 says "contested ... overrides never create labels" while the same paragraph and `test_labels` (P:309) give labels from contests later resolved `applied`. "Confirmed by a person of higher rank" does not say higher than whom, and a rank-4 setter can never be confirmed. Nothing says whether a later-resolved contested override overwrites newer state. Rule 4 does not say whether it counts overrides by any actor or only peers, nor what the window is measured from. Second-override delay (2-5 days) and confirm delay (1-3 days) are in prose, not in the parameter table (P:15-17 says one row per key), and their distributions are unstated.
* **Rationale & Recommendation:** Say "unresolved contested", define the rank reference (above the setter), specify the overwrite and window rules, and move the delays into the table.

### M24. Owner accuracy has no stored truth or column - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-design`, `egm-zoom-out`
* **Affected Scope:** D:170-171, D:174; P:77-87, P:210-218, P:266
* **Discrepancy Description:** D:170 says owner truth is "the policy's area-to-owner table", but the policy files carry no owners (owners live in `team_v*.yaml`). The `scores` DDL has no owner column, so owner accuracy has no stored source although D:171 says every reported score is a stored row. The report may read only `scores`, `decisions`, `promotions`, `episodes`, but label yield needs `labels` and the "changed instruction sentences" need `prompt.md` files.
* **Rationale & Recommendation:** Define the owner-truth source and add columns, or drop owner accuracy. List the report's real inputs.

### M25. Scope: both real providers are built unconditionally, contradicting P:9 - Severity: Major (scope advice)
* **Reviewer Lens:** `egm-zoom-out`, `egm-comprehension`
* **Affected Scope:** P:9, P:136, P:263, P:279; D:51, D:293, D:299
* **Discrepancy Description:** P:9 says conditional branches get no files, yet Stage 1 builds `dspy_codex.py`, `codex_cli.py`, `fake_codex.sh`, a stub engine and tests for both, while the default is an open Stage 0 decision. The CLI path costs about 16k input tokens per call (28,900 calls is about 470M tokens) against an unmeasured cap. R1's "API key is the fallback" and D:293 Alt 6 imply three providers but the API-key provider has no files.
* **Rationale & Recommendation:** Let Stage 0 choose the default, build only that path plus `fake` in Stage 1, add the other by amendment. Correct R1 and Alt 6.

### M26. Scope: Q6b headroom check comes after the most expensive build - Severity: Major (scope advice)
* **Reviewer Lens:** `egm-zoom-out`, `egm-implementation-readiness`
* **Affected Scope:** D:169, D:253-254; P:289
* **Discrepancy Description:** Stage 1 builds about 30 source files and 19 test files before Q6b is checked in the Stage 2 pilot, although Q6b needs only the baseline prompt and about 150 policy-labeled tickets. Q6a's TF-IDF ceiling (trained on 1,000+ bugs, version 1 only) is a weak proxy for what a prompt learns from about 50 corrections and says nothing about whether the loop can reach the headroom. Q6b compares arm A's stream accuracy (which includes post-drift weeks) with a version-1 ceiling, and with ceiling at least 0.65 and margin at least 0.10 the 0.80 upper bound is effectively vacuous. Q6a's policy version is not stated.
* **Rationale & Recommendation:** Move baseline drafting and Q6b into Stage 0 and replace the ceiling comparison with an arm-D-style learning curve at 50-60 labels.

### M27. Scope: G2 ownership core is the largest block and mostly unexercised - Severity: Major (scope advice)
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** D:52, D:72, D:173, D:176-192; P:43-49, P:92, P:239, P:308
* **Discrepancy Description:** The human model produces at most a correction plus a second override 2-5 days later, or a single reassignment, so `peer_change_limit` = 2 within 24 hours is unreachable, `rejected` row 1 never fires (scripted actors are always in the roster), and `denied` and setter-resolve are never generated. Contested overrides arise only from second overrides (about 1 per week), and second overrides carry reason `context_changed`, which removes labels rather than makes them. Net, authority, resolution, sweep, `override_resolutions` and the peer window touch well under 1 label per week of about 7, but cost `authority.py`, `human.py` (11 draw purposes), 2 DDL tables and the heaviest test file. G2 is justified by the product vision, not the research question.
* **Rationale & Recommendation:** For Phase 1 collapse to applied-or-not plus the label-eligibility rule (owner or rank 3 or higher, `bot_wrong`, settle period), moving contested, peer and second-override to Future Improvements, or cut `p_second`, the peer window, `denied` and `expired` and run a label-noise sensitivity.

### M28. `thread_id`, chat adapter interface and G5 seam missing from `interfaces.py` - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`, `egm-zoom-out`
* **Affected Scope:** P:119-133, P:279; D:74, D:91
* **Discrepancy Description:** `interfaces.py` defines `InboundMessage` and `OverrideEvent` but no outbound chat protocol or `ChatAdapter`, so `triage/service.py` "sends replies" with nothing to send through, while the architecture test forbids triage importing `sim`. `thread_id`, `author` and the bot's actor string and rank-0 roster handling (the roster example omits the bot, D:28 vs P:89) are undefined. `thread_id`, the issue-record reply and `chat.py` have no Phase 1 consumer (G5 is speculative).
* **Rationale & Recommendation:** Either add `ChatAdapter(Protocol)` to `interfaces.py` with fixed `author` and `thread_id` values, or demote G5 to Future Improvements and delete the unused fields.

---

## Nits

1. **Wall-clock figures disagree.** D:250 and D:330 say the plan's CLI wall-clock is 75-117 hours (stale 29,500-call budget, F:37); P:260 says 73-115 (28,900 calls). Pick one. *(all reviewers)*
2. **Stage 0 probe name and Q5 scope.** P:272 names `spikes/dspy_gepa_probe.py` but F:41 says `spikes/dspy_engine_probe.py`. D:244 lists Q1-Q4 and Q6a for Stage 0 while P:272 and P:275 add Q5. The GEPA proposer is a conditional branch with no files (P:9), so Q5 looks speculative.
3. **"No scipy dependency" (P:11)** is wrong in letter because scikit-learn 1.5.2 requires scipy. A custom bootstrap for a frozen verdict function is still defensible; reword.
4. **Render split ambiguity (P:116).** "Split at the line `Message:`" collides with arm B example lines that also begin `Message: "..."`. Specify the last (or first) line exactly equal to `Message:` or rename the example prefix. `test_prompt` covers this only indirectly.
5. **DDL omits triggers and pragmas.** P:160, P:238, D:236: append-only triggers appear only as comments, no `PRAGMA foreign_keys=ON` or WAL, and no indexes.
6. **Constants outside the "single authoritative table".** Gate batch size 40 (and what "batch" means in the 2% error rule, P:141 vs P:149), the 2% threshold, 400 per component, 800 fetched bugs, 600-character cut, 120-character title, fetch rate limit, 50/50 reason split, `candidates_per_run` vs fixed three variants, and parameter cells carrying prose such as "101 and up".
7. **Q2 three-vote fallback** adds about 1,800 calls per seed but the per-episode caps (P:67-68) are not updated.
8. **Where results are recorded.** Scale-down decisions, the Q6b result and the Q3 usage-cap observation go to `docs/research/STAGE0.md` (P:261) but that file is Stage 0 only, and Stage 2/3 allowlists do not modify it.
9. **Baseline freeze timing.** P:114 freezes the baseline and records its hash in `prereg.yaml` "before any Stage 2 run", but `prereg.yaml` is created in Stage 2 and the hash is added in Stage 3 (P:294). The Q6b failure path (P:289, D:254) changes the grouping the baseline was drafted from.
10. **DSPy path model and effort.** P:136 `OpenAICodexLM(...).complete(request)` names neither model nor reasoning effort, though the request hash includes effort (R2). Confirm in Stage 0 that it is applied or drop it from the hash. `provider_version` is only the DSPy version.
11. **Fake provider cannot produce an end-to-end promotion.** Accuracy is independent of the prompt, so Stage 3 smoke only needs a `promotions` row, probably `rejected`. Add a bundle-dependent mode and specify the fake's chatter behavior.
12. **Smoke and sensitivity runs use primary seeds.** P:283, P:295, P:301, D:201, D:203: fake-provider smokes leak nothing, but the sensitivity run re-reads primary audit sets under a different experiment id. State the exceptions or use dev seeds.
13. **Proposer templates and `kill.py`.** Content of `proposer_summarize.md` and `proposer_rewrite.md` is unspecified and not frozen; where `kill.py` resolves `runs/KILL` and when the sweep stamps `expired` is not stated.
14. **Redundant structures.** `improvement_runs` and `promotions` are both one row per run (merge), `label_uses` could be a column, append-only triggers on 10 tables are arguably over-built for single-process work, and the `test_db` "two writer processes inserting 200 rows each" contradicts the single-process design (D:232, D:316).
15. **Chatter is smoke-level only.** 2 of 32 messages per week (about 32 per episode) is too few for a false-positive rate and is never corrected. Say it is a realism feature, not a metric. Chatter is also absent from gate and audit sets, so chatter regressions are never gated.
16. **Report-only machinery enlarges the build.** Pre-drift audit (450 calls per seed, the first scale-down item), recovery metric ("noisy by construction"), per-area and owner accuracy and harsher-human sensitivity run do not affect the verdict. Consider Future Improvements.
17. **Gate A best-of-3 is the main cost driver for little ranking power.** At 80 items the SD of a difference between two similar rewrites is about 5 points. Justify with a pilot ablation (best on A vs a random pick on B) or start with one candidate per run.
18. **Priority learnability not examined.** Truth priority is the Bugzilla severity map with `"*": P3`, probably mostly P3, so part of C's gain is learning the P3 prior. Report priority and area accuracy separately and have Stage 0 report the priority marginal.
19. **Number inconsistencies.** D:64 "about 7 a week" corrections vs P:93 about 9.5 corrections and 7 labels. P:135 `calls` has `UNIQUE (request_hash, repeat_index)` although `repeat_index` is in the hash (harmless). P:70-71 two overlapping hand-written injection sets (10 bait, 20 adversarial).
20. **Power test constants (P:262, P:336).** `test_power` is fixed at 120 items and 24 discordant. Read `gate_b_size` from config with discordant at 20% of it, and record observed discordance in the Stage 3 pilot since the power argument assumes 20%.
21. **Stage exits omit lint, type and coverage checks** (P:347-353 vs P:275, 283, 289, 295). Add or mark informational. Stage 1 modifies `pyproject.toml` but not `uv.lock` (P:282 vs P:11).
22. **Reproducibility.** `data/raw/` and `data/tickets.jsonl` are git-ignored and Bugzilla content mutates, with only a file hash recorded and no archived copy. `test_dataset` against 30 fixture records cannot check the 400-per-component cap. `dataset.py` "seeded random" has no seed value and the order of capping and dedup is unclear. If a v2 half has under 150 usable bugs there is no fallback (freeze rule only merges v1 groups, P:87).
23. **`label_uses` scope.** P:200 and P:257 do not say whether rows are written for all current labels or only those in the 100-label file (P:251).
24. **Wording and small terms.** "Optimizer batch loop", `probe` caller, "local `--oss` model" (D:248, P:9), "EGM" in the footer, `ceil(0.8n)` should use integer arithmetic, and the promoter's read set omits `team.yaml`, which the render needs (D:129).
25. **Audit set overlap with stream within seed relies on set-level disjointness only**; the audit reader enforcement is procedural (see M21).
26. **"Three implementations" claim** in D:293 and D:299 overstates what is built (see M25).
27. **P:116 vs P:136 `Request` content** for the DSPy path should be reconciled with the schema fix in M5 when the template line is added.

---

## Cross-checks that passed

Heading hierarchy and section cross-references resolve. Every test file in the matrix appears in exactly one stage's file list. Budget arithmetic, gate power figures, gate test cases (18/6, 20/14, 14/10), ceil(0.8n)=4, daily order wording (D:198 vs P:257), `week1_start` 2027-01-04 being a Monday, append-only and mutable table lists between D and P, and CUJ-to-test coverage were all verified consistent.
