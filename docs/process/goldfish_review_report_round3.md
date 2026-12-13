# Goldfish Review Report (Round 3)

**Target:** `/home/shrinet82/projects/RSI/design.md` (Draft 3, "D") and `/home/shrinet82/projects/RSI/implementation_plan.md` ("P"), reviewed as one set. Context read: `/home/shrinet82/projects/RSI/docs/research/STAGE0_codex_findings.md` ("F").

Reviewers got no prior findings and no GoldfishContext. Line numbers are the reviewers' own and were not re-verified, so spot-check before editing.

## Overall verdict: NOT READY

A developer could not build Stages 0 to 4 from these two documents without making design decisions. The arithmetic (call budget, wall-clock, gate power, label yield, dates) was re-derived independently by four reviewers and checks out. The problems are structural:
- Stage 0 depends on Stage 1 files.
- The DDL has no place for ticket text or for scores.
- Several trust-boundary statements contradict the component lists.
- Several "exact" items disagree between the two documents.

Counts: **7 Blockers, 30 Majors, 22 Nits** (after deduplication).

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-implementation-readiness` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |
| `egm-codebase-details` | not requested (no code exists) |

Reviewer lens abbreviations: design = DES, structural = STR, implementation-readiness = IMP, zoom-out = ZOO, comprehension = COM.

---

## Prioritized Findings

## BLOCKERS

### B1. Stage 0 cannot meet its exit check inside its own file allowlist - Severity: Blocker
* **Reviewer Lens:** DES, STR, IMP, ZOO, COM (all five)
* **Affected Scope:** P 8, 50, 61, 88, 202-206, 210-211, 221, 225; D 160-161, 193, 234, 236-243
* **Discrepancy Description:**
  - Stage 0 is declared to answer Q1 to Q6 with no `src/`. Q4 needs at least 6 areas with 300 or more bugs each, which needs the area grouping in `data/policy_v1.yaml`. Q6 needs the TF-IDF ceiling and the baseline prompt scored on 150 tickets.
  - Those need `data/policy_v1.yaml`, `data/policy_v2.yaml`, `prompts/baseline.md`, `research/scripts/build_dataset.py` and `data/tickets.jsonl`. All of them are Stage 1 files (P 210-211).
  - D 160 says the mapping files are "produced and frozen in Stage 0". P 205 says to freeze them "in Stage 1".
  - P 8 forbids touching files outside the stage list.
  - P 61 lets Stage 0 merge under-300 groups into `general`, which edits a Stage 1 file.
  - P 88 and D 193 say the baseline is drafted blind and frozen before Stage 2, so it cannot be tuned in Stage 0.
  - The dataset SHA-256 goes into `docs/research/STAGE0.md` (P 50) from a Stage 1 script.
  - Q1's 10 bait tickets have no file in Stage 0. The only adversarial file is a Stage 3 file (P 225).
  - P 221 repeats Q6 at the Stage 2 exit as "repeat Stage 0 Q6", which shows Stage 0 could not do it.
  - The dataset keeps only components named in `policy_v1.yaml` (P 50), but the policy is defined from component counts (P 61). This is circular.
* **Rationale & Recommendation:**
  - Pick one ordering and state it in both documents.
  - Option 1: move the policy drafts, roster files, `baseline.md`, `build_dataset.py`, the bait-ticket file and the git-ignored dataset into Stage 0, or add a Stage 0b.
  - Option 2: split Q6 into Q6a (TF-IDF ceiling on a provisional grouping, Stage 0) and Q6b (baseline accuracy, Stage 2).
  - Name the spike that actually runs the baseline.
  - State which Q6 run decides the pass.
  - State whether the Q6 measurement may influence the baseline wording.
  - Break the policy/dataset circularity.
  - Restate D 234 and P 206.

### B2. No table holds ticket or message text, but at least five consumers need it - Severity: Blocker
* **Reviewer Lens:** IMP, DES
* **Affected Scope:** P 117-172 (DDL), 120-125, 187, 88, 198, 220, 251; D 68, 122, 214
* **Discrepancy Description:**
  - `decisions`, `labels` and `overrides` hold no text and there is no `messages` table.
  - Text is needed for:
    - the optimizer input `excerpt` (P 187);
    - arm B's `Message: "<first 300 chars>"` examples (P 88);
    - arm D's TF-IDF training (P 198);
    - the promoter's copy check (D 214);
    - near-duplicate checks.
  - `triage` may not import `sim` (D 68, P 251), so the text source is undefined.
  - P 220 says Stage 2 needs "no schema change expected", so Stage 1's "exact" DDL cannot support Stages 2 and 3.
* **Rationale & Recommendation:**
  - Add an append-only `messages(message_id, thread_id, ticket_id, text, sim_time)` table in Stage 1, or a text-lookup interface in `interfaces.py`.
  - State who writes it and who reads it. The optimizer package must not.
  - Align `InboundMessage` and `OverrideEvent` with it.

### B3. Chatter and non-ticket messages, `message_id` to `ticket_id`, and the failed-call path are unrepresentable - Severity: Blocker
* **Reviewer Lens:** IMP, DES, COM, STR
* **Affected Scope:** D 82, 84, 162; P 64, 104, 108-110, 120-125, 186, 247, 249, 253
* **Discrepancy Description:**
  - CUJ 1 says a non-ticket "creates no issue", and `test_triage_core` says "no decision of type ticket" (P 249).
  - `decisions` has `ticket_id NOT NULL UNIQUE`, `decision_id = 'd_' || ticket_id` and `is_ticket NOT NULL` (P 120-125). The `is_ticket` column implies that non-tickets are stored.
  - Chatter has no ticket id (P 64).
  - The chatter false-positive rate (D 162, P 253) needs a stored per-message outcome.
  - Nothing maps `message_id` to `ticket_id`, yet the test "duplicate message id → one decision" depends on it.
  - Undefined:
    - what `is_ticket`, `priority` and `owner` hold on a `needs_human` row;
    - how a real ticket the model calls `is_ticket=false` is scored, corrected or labelled;
    - what triage does after a `ProviderError(timeout)` or `invalid_json` persists past the single retry. `is_ticket NOT NULL` cannot be filled.
* **Rationale & Recommendation:**
  - Define the chatter id scheme (for example `ch_<seed>_<n>`) and the `message_id` to `ticket_id` mapping.
  - State which rows chatter produces, or drop `is_ticket` from `decisions`.
  - Define the `needs_human` row and say a missed ticket counts as wrong.
  - Add an error-handling table covering triage, gate, audit and the promoter.

### B4. No storage for stream, gate or audit scores - Severity: Blocker
* **Reviewer Lens:** IMP, STR, COM, DES, ZOO
* **Affected Scope:** D 118-124, 165, 194; P 65, 117-172 (DDL), 231, 233, 253
* **Discrepancy Description:**
  - D 123 says the audit reader "writes `audit_log` and result rows", and the runner writes "results". The DDL has no results table.
  - `audit_log` is free text (`detail TEXT`).
  - Ground truth is "computed, never stored" (P 65), and `decisions` has no correctness column.
  - The inputs to the Pass Rule, per-area accuracy, the recovery metric and calls per arm therefore have no source. `headline.py`, `report.py` and `metrics.py` have no defined input.
  - `episodes` lacks the prompt hash the design promises (D 305).
  - P 65 says set files carry "policy-derived labels written in". Gate B is drawn up front and may be pre- or post-drift, so the version used for those labels is undefined.
* **Rationale & Recommendation:**
  - Add an append-only `scores` or `results` table (arm, seed, set, ticket_id, correct, area/priority truth, policy version).
  - Name the writer and add a test.
  - Or state that scores are derived from `decisions` plus the policy and name the files.

### B5. `optimizer/input.py` sits inside the optimizer package, which must not read the database - Severity: Blocker
* **Reviewer Lens:** IMP, STR, COM, DES
* **Affected Scope:** P 189, 212, 225, 226, 251, 258; D 119, 122, 139
* **Discrepancy Description:**
  - P 189 and `test_architecture` (P 251) forbid the optimizer package from importing anything that reads `data/`, gate or audit paths, or `db`.
  - Stage 3 puts `src/rsi/optimizer/input.py` in that package (P 225). `test_input` (P 258) shows it builds the input from labels and decisions, which are in the database.
  - D 122 and the diagram at D 139 attribute this job to the Label deriver, outside the optimizer.
  - `test_architecture.py` is a Stage 1 file. Its optimizer clause is vacuous until Stage 3, and Stage 3's Modified list (P 226) omits it.
* **Rationale & Recommendation:**
  - Move the input builder to `ownership/` or the runner, with a rows-in, file-out signature. Keep only `propose.py` in `rsi.optimizer`.
  - Reconcile the D diagram and component table with P.
  - Add `test_architecture.py` to Stage 3's modified files.
  - Make the allowed-import list explicit.

### B6. The format of a candidate file contradicts itself - Severity: Blocker
* **Reviewer Lens:** IMP, STR, DES, COM
* **Affected Scope:** P 92, 259, 260; D 214
* **Discrepancy Description:**
  - P 92 says the harness assembles the candidate file from the incumbent's fixed regions plus the new editable region.
  - `test_propose` (P 259) says `c1.md` to `c3.md` "each hold only an editable region".
  - `test_checks` (P 260) and D 214 check that placeholders and fixed regions are kept byte for byte. That check is meaningless on editable-only files.
  - "The harness" is not a named module, and the optimizer writes only to quarantine.
  - The quarantine layout across runs is undefined: flat `c1.md` to `c3.md` or a per-run directory, and stale-file handling. "Subdirectory file → rejected" (P 260) is in tension with a per-run layout.
* **Rationale & Recommendation:**
  - Define the quarantine file as the full prompt, or as editable-only with a separate assembly step. State which module assembles it and which trust boundary it sits behind.
  - Fix the tests to match, and define the per-run quarantine path.

### B7. The promoter must read audit ticket text, but only `audit_reader.py` may open audit files - Severity: Blocker
* **Reviewer Lens:** COM, DES, IMP, STR, ZOO
* **Affected Scope:** D 34, 122, 191, 214; P 256, 260
* **Discrepancy Description:**
  - D 214 and `test_checks` (P 260) reject candidates with a 40-character run from "any stream, gate or audit ticket text". D 122 gives the promoter "ticket text".
  - D 191 says only `audit_reader.py` opens audit files and any other read is refused and logged. D 34 says audit data is read only to report results.
  - This is a direct contradiction. The accept/reject outcome also leaks audit information to the optimizer's loop.
  - The architecture test checks only the optimizer package, so the leak is untested.
* **Rationale & Recommendation:**
  - Either drop audit text from the copy check (the optimizer never sees audit text, so this is the simplest fix), or have `audit_reader` publish a precomputed hashed n-gram index that is not counted as a read.
  - Update D 122 and `test_architecture` either way.
  - Say which stream tickets count: only past ones, or future ones too.

---

## MAJORS

### M1. The `calls` table location contradicts across documents, and the shared cache couples arms and distorts "calls per arm" - Severity: Major
* **Reviewer Lens:** DES, COM, STR, IMP, ZOO
* **Affected Scope:** D 119, 132, 138-139, 165, 192, 226-230; P 3, 43, 110, 163, 174
* **Discrepancy Description:**
  - D says one SQLite database per (arm, seed) holds `calls` (D 226, 228, diagram label "one per episode").
  - P puts `calls` in `runs/<experiment_id>/calls_<seed>.db`, shared by all arms of a seed, and says it is in no `rsi.db`.
  - P 3 gives the design precedence only for the Pass Rule, trust boundaries and seniority, so the design wins here by default and the plan is wrong.
  - With a shared cache the first arm to run pays for identical requests and later arms get free hits. "Calls per arm" is therefore order-dependent. It is a reported metric and the justification for the missing compute-matched control (D 192).
  - Arms A and C also share responses until C's first promotion. This is not declared.
  - `episodes.calls_used` lives in `rsi.db`, but the cache database is per seed.
  - Schema-file split is unstated (P 162, 174).
* **Rationale & Recommendation:**
  - Update D 226, 228, 119 and the diagram to name the shared file.
  - Define calls per arm as logical requests issued (hits plus misses) per episode, stored per arm.
  - State the arm-coupling effect and say where the counter lives.

### M2. `cap_episode_calls` has the wrong scope, so it cannot bind - Severity: Major
* **Reviewer Lens:** DES, ZOO, IMP, COM, STR
* **Affected Scope:** P 43, 110, 193; D 28, R7
* **Discrepancy Description:**
  - 6,400 is justified as "worst case 5,832 plus margin", but 5,832 is the all-arms, one-seed total (P 193).
  - An episode is one (arm, seed) (D 28). Arm C's worst case is 512 + 6×566 + 300 audit, about 4,208, so the cap is roughly 50% above that and about 8× what arms A and B need.
  - `cap_proposer_per_run` = 30 has no derivation against the 6 proposer calls budgeted.
* **Rationale & Recommendation:**
  - Make the cap per arm (about 4,400 for C and about 900 for A and B), or rename it a per-seed cap and charge it across arms.
  - Derive `cap_proposer_per_run` from the call structure (see M10).

### M3. The Pass Rule hard-codes week 16 and 150 tickets, but the pre-registered scale-down changes them - Severity: Major
* **Reviewer Lens:** DES, COM, STR, IMP, ZOO
* **Affected Scope:** D 16, 28-29, 198-206; P 3, 18-46, 26, 195-196
* **Discrepancy Description:**
  - D 198 says "end of week 16" and "150 tickets per seed". P 195 scale-down step 2 cuts `weeks` to 12 and `drift_week` to 6.
  - `weeks`, `audit_size` and `drift_week` are marked "Verdict? no" in P, although the Pass Rule uses them.
  - The "n < 4 not testable" threshold (D 206) is a verdict number that is not in the Parameters table.
  - Raising `gate_b_size` to 160 (P 196) is not reflected in D 218.
* **Rationale & Recommendation:**
  - Word the Pass Rule as "end of the final week (`weeks`)".
  - Mark `weeks`, `audit_size`, `drift_week` and the minimum-n as verdict parameters, or add an explicit scale-down clause to the design.

### M4. The pre-registration is tagged before the verdict code exists, and bootstrap is specified in three places - Severity: Major
* **Reviewer Lens:** DES, ZOO, IMP, STR
* **Affected Scope:** P 18-46, 44-45, 226-232, 253; D 198-206, 311
* **Discrepancy Description:**
  - `prereg-v1` is tagged at the end of Stage 3. `headline.py`, which computes the Pass Rule, is created in Stage 4, so the verdict computation is not frozen. D 311 says the experiment runs "with no changes" after the freeze.
  - Bootstrap code appears in `experiment/metrics.py` (Stage 2), the gate (Stage 3) and `headline.py` (Stage 4), with no single shared implementation named.
  - The resampling algorithm, the RNG and the p formula are not stated, so "expected p within 0.005" (P 253) has no defined expected value.
  - `experiment/PREREG.md` has no specified contents, and it is markdown rather than machine-readable.
* **Rationale & Recommendation:**
  - Move `headline.py` and its test before the freeze, or record its hash in PREREG.
  - Use one bootstrap function in `experiment/metrics.py` for both the gate and the headline, and specify it exactly.
  - Use a machine-readable PREREG block or `config/prereg.yaml`.

### M5. A contested override later resolved `applied` has undefined label status, settle clock and setter; seniority rule 4 does not name a setter - Severity: Major
* **Reviewer Lens:** COM, DES, STR, IMP
* **Affected Scope:** D 170-183, 176, 179; P 129, 133-141, 240-241
* **Discrepancy Description:**
  - D 179 and `test_authority` let a contest resolve as `applied` and update the assignment.
  - D 183 says "Contested ... overrides never create labels" but also requires "the last applied override" to have reason `bot_wrong`.
  - `overrides.outcome` stays `contested` (append-only) while `override_resolutions.resolution` is `applied`. Nothing says whether that counts as applied for label creation or for the 48-hour "no further applied change" test.
  - Neither the resolver nor the original actor is named as the new setter or `set_by_rank`.
  - Rule 4 (peers) says only `applied` or `contested`. Rules 2 and 3 say who becomes setter, but rule 4 does not.
  - Who runs expiry sweeps is not assigned (`resolve(...)`, P 175).
  - Whether an area override re-derives `assignments.owner` is undefined, and so is "owner at the override's time" for an area that no longer exists in `team.yaml`.
* **Rationale & Recommendation:** Add an effective-outcome rule (outcome plus resolution) and a state-transition table for `assignments` per outcome, with the setter, rank and owner after each. Add `test_authority` and `test_labels` cases.

### M6. The simulator never reaches the contested, peer, denied or expired paths - Severity: Major
* **Reviewer Lens:** ZOO, DES
* **Affected Scope:** P 36, 37, 63, 66, 240; D 170-183; DDL `override_resolutions`
* **Discrepancy Description:**
  - The scripted human gives each wrong ticket one override. Non-error reassignments target a correct ticket whose setter is the bot (rank 0). Every override is therefore applied on first touch.
  - `p_confirm`, `contest_expiry_days`, `peer_change_*`, rules 3 to 5, the resolutions table, out-of-office windows, backups and `unassigned` never occur in the stream. They are exercised only by unit tests.
  - P 66 step 3 describes confirmation of contested overrides as though it happens.
  - Owner accuracy is "reported, not claimed", with no definition of owner truth. The setter-accepts path (D 179) is never simulated. Both owner and backup out-of-office never occurs with the listed weeks.
* **Rationale & Recommendation:**
  - Cut Stage 1 to a rank-eligibility rule plus applied-only overrides, and defer the machinery to Future Improvements.
  - Or keep it, label it "not on the experiment's critical path", and have the human model create stacked overrides so the paths are exercised.

### M7. The kill-switch semantics conflict: `ProviderPaused(kill)`, "triage continues", R7 and the lock claim - Severity: Major
* **Reviewer Lens:** IMP, COM, STR, DES
* **Affected Scope:** P 99-100, 111, 189, 260; D 106, 214, 222, 294-295 (R7)
* **Discrepancy Description:**
  - `ProviderPaused(reason in {login_expired, usage_cap, kill})` "stops the episode; resumable" (P 100).
  - CUJ 5 says only the optimizer call is refused, the run ends `halted`, and triage continues.
  - Nothing says which exception a refused optimizer call raises, or who owns the kill check.
  - R7 says "kill check on every call", but P 111 checks only before proposer calls and under the promotion lock. After a kill the promoter's gate scoring continues for up to about 500 calls.
  - "Kill and promotion cannot interleave" is claimed under a file lock, but the killer (`touch runs/KILL`) does not take the lock. The runner is single-process, so the lock serializes nothing.
  - The lock path and mechanism are not in the root tree (P 115).
  - "Existing reverts are never blocked" refers to an automatic revert that is deferred.
  - `improvement_runs.status` has no `paused`, and `promotions.gate_a_scores` and `from_bundle` are NOT NULL even when all candidates fail the checks.
* **Rationale & Recommendation:**
  - Remove `kill` from `ProviderPaused` or define a separate refusal error handled only by the improvement run.
  - Reword R7, and name the kill-check owner and the lock path.
  - Keep the atomic rename, the single read of the bytes and the kill check just before the rename. Drop the lock claim.

### M8. Provider-error and invalid-response handling at consumers is undefined - Severity: Major
* **Reviewer Lens:** IMP, COM, STR
* **Affected Scope:** P 108-110, 168, 247; D 84
* **Discrepancy Description:**
  - After a provider timeout or non-zero exit and one retry, it raises `ProviderError`. Nothing says what triage, gate, audit or the promoter does: `needs_human`, skip, count wrong, or abort.
  - `calls.status = 'invalid'` rows exist, yet `badjson` raises `ProviderError(invalid_json)`, which goes to `audit_log` and is not cached. A rerun then repeats it, against "rerun reuses stored responses".
  - Provider-level invalid JSON and triage-level schema-invalid or out-of-list answers both map to `status='invalid'`. The writer is not named.
  - A tool-event violation maps to `ProviderError(nonzero_exit)`, which is the wrong kind and is retried.
* **Rationale & Recommendation:** Add an error table (error kind, who writes the `calls` row, behaviour per consumer). Add a distinct `tool_event` kind that is not retried.

### M9. The candidate length bound leaves the optimizer almost no room - Severity: Major
* **Reviewer Lens:** DES, COM, IMP
* **Affected Scope:** P 31, 76, 88, 92; D 214, 218
* **Discrepancy Description:**
  - The editable text must stay within ±30% of the incumbent and at most 1,500 characters. The baseline editable region is about 215 to 220 characters, so the bound is roughly 150 to 280.
  - The `by_area` and `contrast` variants ask for one rule per confused area and three contrast rules. They cannot fit.
  - Most candidates would be rejected before scoring, which undermines the power and false-negative claims (D 218). Arm B injects 8 full examples, so C is structurally handicapped.
  - The bound compounds across promotions.
* **Rationale & Recommendation:** Use absolute bounds (for example 150 to 1,500 characters, or max(incumbent×1.3, 600)), or a longer baseline. State the bound in characters and re-run the power test and the Stage 3 candidate pass-through test.

### M10. The proposer and call contract is incomplete - Severity: Major
* **Reviewer Lens:** IMP, COM, STR, ZOO
* **Affected Scope:** P 92, 97, 108, 193; D 210
* **Discrepancy Description:**
  - `max_output_tokens=200` cannot hold a 1,500-character rewrite of about 375 tokens. The Codex command has no max-token flag, so enforcement is undefined.
  - `json_schema` is required, but no schema exists for summarize and rewrite, which are free text.
  - The call structure is unstated. D 210 says "summarize, rewrite, repeat with three variants". The budget assumes 6 calls (3 summarize plus 3 rewrite), but 1 plus 3 would be 4.
  - With request-hash caching and no temperature, repeated summarize requests collapse into one call unless the repeat index differs. P 92 says diversity comes from the variant and repeat index without saying how.
  - How `prompt.md` splits into `system` and `user` (which determines `request_hash`) is not stated.
  - The `-C` empty-directory location and `CODEX_HOME` setting are not in `config/providers.yaml`.
  - The optimizer signature (D 210) omits the provider handle that R6 says it receives.
  - `ModelProvider` has no signature in `interfaces.py`.
* **Rationale & Recommendation:** Specify the proposer schemas (for example `{"text": str}`), the token handling, the exact call sequence and repeat index, the system/user split, and the cap rationale. Add the `ModelProvider` protocol.

### M11. Stale area names in a promoted prompt contradict "the prompt keeps working" - Severity: Major
* **Reviewer Lens:** ZOO, DES, IMP
* **Affected Scope:** D 100, 189, 214; P 92
* **Discrepancy Description:**
  - D 100 says the prompt keeps working because the area list is filled in at run time.
  - The editable text is optimizer-written, and `by_area` regroups "one short rule per confused area". A pre-drift promoted prompt can name `ui-chrome` after the area is gone.
  - The staleness rule drops old labels and examples but does not scrub learned text. Nothing in the candidate checks forbids area names, and the rewrite input does not include the current area list.
  - This is an asymmetry between B and C that biases the headline, and it is unacknowledged.
* **Rationale & Recommendation:** State it as an expected arm-C failure mode that the experiment measures, and weaken D 100. Alternatively add a candidate check, a reset of C's prompt at the drift, or the area list in the rewrite input. Add a test either way.

### M12. The Stage 1 exit claims CUJ 4, which needs arms and tests that exist only in Stages 2 and 3 - Severity: Major
* **Reviewer Lens:** STR, IMP, ZOO, COM, DES
* **Affected Scope:** P 214-215, 270; D 98-100
* **Discrepancy Description:**
  - The Stage 1 exit says "CUJ 1, 2 and 4 pass with the fake provider".
  - CUJ 4 coverage (P 270) lists `test_few_shot` (Stage 2) and `test_trigger` (Stage 3). The "B, C, D no longer use old labels" clause needs those arms.
  - `test_admin` and `test_prompt` (area list filled at run time) are omitted from the coverage list.
  - The Stage 1 smoke command runs 2 weeks with drift at week 8, and `--set` arrives only in Stage 3. Nothing tests the admin applying `team_v2.yaml`, the version bump or the staleness rule.
* **Rationale & Recommendation:** Limit the Stage 1 exit to the drift mechanics (policy bump, admin writer, set switch via a runner config override). Define the admin-writer API. Assign the staleness checks to the stages that deliver them, and add `test_admin` and `test_prompt` to the coverage.

### M13. Pilot and dev episodes in Stages 2 and 3 are under-specified and can consume the primary seeds' audit sets - Severity: Major
* **Reviewer Lens:** ZOO, DES, COM, IMP, STR
* **Affected Scope:** P 22, 215, 221, 227, 256; D 191
* **Discrepancy Description:**
  - The Stage 2 exit scores arm A on a "150-ticket post-drift-style sample", which is undefined. If it is the real post-drift audit set it spends the one permitted read.
  - Pilot results can drive policy or data changes ("If not, stop: change the policy grouping").
  - `--seed 1` is used for smoke runs, but the primary seed values are never defined (`seeds_primary` is only a count of 5).
  - An 8-week episode with `drift_week = 8` sees the drift only in its last week. It is unclear whether `drift_week` is overridden.
  - "About 900 calls" for Stage 2 is not derived, and the real 8-week arm C episode in Stage 3 (about 1,400 calls) is missing from the budget.
  - Which policy version scores the baseline, and the training and held-out split for the ceiling, are unspecified. The majority-class floor has no threshold.
* **Rationale & Recommendation:**
  - Name the primary seeds in PREREG and reserve disjoint development seeds (for example 101 and up) with their own audit sets.
  - Forbid dev runs from reading primary-seed audit sets.
  - Define the sample, the drift setting and the call count of each pilot. Score pilots on stream or gate data.

### M14. Trigger and gate-size calibration cannot be applied under the allowlist, and a gate-size change has no budget re-derivation - Severity: Major
* **Reviewer Lens:** IMP, STR, DES
* **Affected Scope:** D 218, 311; P 43, 67, 193-196, 226-227, 262
* **Discrepancy Description:**
  - D 311 says gate size and trigger are calibrated before the freeze with the Stage 3 power test. The power test calibrates only the gate.
  - Trigger parameters live in `config/experiment.yaml`, which is in no stage's Modified list. Stage 3 modifies only `config/gate.yaml`.
  - If the power test fails, `gate_b_size` rises from 120 to 160 (P 196). That adds about 80 calls per run, about 2,400 over 5 seeds with 6 runs each. The cap, the budget, the wall-clock check and the 26% figure are not recomputed.
  - Q3 and the scale-down order are fixed in Stage 0, before this change.
  - The fallback also assumes a larger B fixes a miscalibrated bootstrap null rate, which it does not.
* **Rationale & Recommendation:** Add `config/experiment.yaml` to the Stage 3 Modified list, or state that the trigger is not recalibrated. Add a worst-case budget row for 160 and fix D 311.

### M15. The Q3 cap probe does not validate the experiment's volume, and the retry margin is too thin - Severity: Major
* **Reviewer Lens:** COM, IMP, DES, ZOO
* **Affected Scope:** D 240 (Q3); P 193-194, 204; F 14, 17
* **Discrepancy Description:**
  - The pass criterion is "no usage-cap error in a 3-day probe of about 3,000 calls" (about 1,000 a day).
  - The experiment makes about 29,500 calls in 3 to 5 days (6,000 to 10,000 a day, about 16,250 input tokens per call). A probe at one tenth of the volume cannot reveal a daily cap the headline would hit.
  - The retry allowance is 1%, but Q1 admits up to 3% invalid JSON and each triggers a retry.
  - The Q2 fallback (3-vote audit scoring) triples audit calls, from 900 to 2,700 per seed, and appears in no budget.
  - The Q1 `--oss` fallback is missing from the conditional list at P 9.
* **Rationale & Recommendation:** Probe at the planned daily rate, or lower Q3's claim to "cap unknown, resume expected" and add a pause and resume plan. Include an extrapolation in the pass criterion, raise the retry margin to at least 5%, and cost the fallbacks.

### M16. The design repeats non-verdict numbers, contradicting its own "numbers live only in the plan" rule, and the plan's Parameters table is incomplete - Severity: Major
* **Reviewer Lens:** DES, COM, STR, IMP
* **Affected Scope:** D 16, 29, 31-32, 88, 164, 176, 183, 188, 193-194, 214, 218; P 3, 14-16, 26, 50, 65, 66, 88, 187, 196, 198
* **Discrepancy Description:**
  - D repeats: 16 weeks, 6 runs, k = 8, 60/30/10, 1 to 48 h, 24 h, 48 h, 0.9, 40 and 600 characters, 120 gate-B items, 60-ticket window, 3 points and 4 weeks. P 3 says "this document wins for every other number".
  - They currently agree, except that D 218 says "about 60%" and P 196 says "about 62%".
  - P's "single authoritative table" omits: 400 bugs per component, the 600/300/120-character cuts, newest 100 labels, 1 to 3 day confirm delay, 50/50 reason split, arm D's 10-label minimum, the 480-ticket stream, `max_output_tokens`, the 20 adversarial tickets, and the minimum-n.
  - P 16 says verdict-column values appear in the Pass Rule, but `audit_size` is marked "no".
  - "Exact versions are listed in the plan" (D 307) conflicts with "intended versions" (P 11).
* **Rationale & Recommendation:** Strip non-verdict numbers from the design (or label them "see plan") and add the missing rows to the plan. Fix 60% vs 62%.

### M17. Initial root creation violates the writer-ownership invariants - Severity: Major
* **Reviewer Lens:** IMP, STR
* **Affected Scope:** P 115, 251; D 230, 304
* **Discrepancy Description:**
  - P 115 has `sim/runner.py` creating the root, including bundle 0001, `ACTIVE` and the `team.yaml` copy.
  - D 230 and P 251 say only the admin writer writes `team.yaml` (with an `audit_log` row) and only the promoter writes `prompts/bundles/` and `ACTIVE` (D 304).
  - Writers of `improvement_runs` and `episodes` are not listed (D 114-124).
* **Rationale & Recommendation:** Add `admin.init_team()` and `promote.init_bundle()` for root creation and state their audit behaviour. Complete the writer table.

### M18. The test infrastructure and file lists are not workable as written - Severity: Major
* **Reviewer Lens:** IMP, STR, ZOO
* **Affected Scope:** P 50, 65, 212, 219-220, 225-226, 231, 243-244
* **Discrepancy Description:**
  - `tests/stage1/conftest.py` is not visible to `tests/stage2` or `tests/stage3`, and no shared fixtures are defined for the fake provider, a temporary episode root or a small dataset.
  - `test_policy` and `test_tickets_sets` read the git-ignored `data/tickets.jsonl`, so they fail on a clean checkout. The only fixture listed is `fake_codex.sh`.
  - Redaction and dedup logic live in `research/scripts/build_dataset.py`, which is not an importable package. `sim/tickets.py` and `sim/chat.py` are not described, and the `triage/core.py` versus `service.py` split is undefined.
  - Stage 2 lists `db.py` as modified though "no schema change expected" (and B2 says it needs one). `test_architecture.py` is needed in Stage 3 but unlisted.
  - `kill.py` is created in Stage 1 but tested only in Stage 3.
* **Rationale & Recommendation:** List a shared `tests/conftest.py` and a committed `tests/fixtures/tickets_small.jsonl`. Move the redaction code into `src/rsi/`, and fix the modified-file lists.

### M19. Policy-version ownership and drift timing are inconsistent - Severity: Major
* **Reviewer Lens:** COM, DES, ZOO, STR
* **Affected Scope:** D 24, 100, 189; P 22, 61, 179
* **Discrepancy Description:**
  - D 24 says the simulator bumps the policy version. D 189, CUJ 4 and P 179 say the admin writer's `team.yaml` edit does. The Terms table defines policy version as the `team.yaml` list version, while the hidden policy has its own.
  - Policy 2 starts "at the Monday of week 8", while the admin edit happens "the same day" with no timestamp. A ticket posted that Monday before the edit gets v2 truth with a v1 list.
  - Which policy applies to a pre-drift ticket corrected up to 48 hours after the drift is undefined, and so is its owner.
  - The audit read "at the start of the drift week" must be ordered before the drift is applied the same Monday.
  - How `team_v2.yaml` is applied (wholesale replacement?) is undefined.
* **Rationale & Recommendation:** Define one authoritative version source. Specify that the admin edit happens at the policy start timestamp, before the first ticket that day. A correction follows the policy in force at the ticket's posting time. State the same-day event order.

### M20. The "same human-noise draws across arms" claim is not achievable as specified - Severity: Major
* **Reviewer Lens:** IMP, DES, ZOO, COM, STR
* **Affected Scope:** D 187; P 65-66, 67
* **Discrepancy Description:**
  - The scripted human acts only on wrong tickets, and picks correct tickets for non-error moves. Both depend on each arm's own errors.
  - A sequential per-seed `random.Random(seed)` therefore diverges between arms. "For each decision, in order" (P 66) conflicts with this.
  - The non-error reassignment's ticket selection rule is unspecified, as are its effect on the live-stream score and how "25% of all overrides" is hit per arm.
* **Rationale & Recommendation:** Key the draws by (seed, ticket_id) from a pre-drawn stream, and specify the non-error selection algorithm and the effect on scoring.

### M21. "Read-once" audit access conflicts with resumability - Severity: Major
* **Reviewer Lens:** IMP, COM
* **Affected Scope:** D 191; P 256
* **Discrepancy Description:**
  - Each audit set is readable once per arm and seed. The audit makes 150 model calls, and `ProviderPaused` mid-audit is a designed failure mode (R1, `test_interleave`).
  - A resume would be refused as a second read, or would re-score.
  - The scheduled audit time is not stated to be simulated or wall-clock.
* **Rationale & Recommendation:** Make the audit a resumable transaction (a "started" and a "completed" record, with only completed reads blocking). State the clock.

### M22. The label timing and lifecycle model is incomplete - Severity: Major
* **Reviewer Lens:** IMP, STR, COM
* **Affected Scope:** D 183; P 140-141, 187, 241
* **Discrepancy Description:**
  - Not specified:
    - when the label deriver runs;
    - the reference time for "no further applied change in the following 48 hours";
    - what happens when a later applied change or a late resolution makes an existing append-only, `UNIQUE` label stale;
    - how often improvement runs trigger, and whether a run consumes simulated time;
    - the order of audit, run and admin apply on the drift Monday;
    - the event flush after the last week and ticket arrival times within a week.
  - `label_uses` is written "when the run ends". Whether labels are consumed by halted or failed runs is undefined, and the trigger arithmetic (P 67) depends on it.
  - `improvement_runs.status='failed'` has no `promotions` row.
* **Rationale & Recommendation:** Add a runner event-loop spec for the week boundary. State the accepted label noise or a supersession rule, and define `label_uses` for non-completed runs.

### M23. Arms B and D do not fit the `decisions` schema, and arm D is under-defined - Severity: Major
* **Reviewer Lens:** STR, ZOO, IMP, COM
* **Affected Scope:** P 123, 198, 254; D 64
* **Discrepancy Description:**
  - `decisions.prompt_bundle` and `prompt_hash` are NOT NULL and G1 says every decision records its prompt version. Arm D has no prompt. Arm B's `prompt_hash` is undefined when examples vary per request, and its retrieved example ids are recorded nowhere.
  - Arm D's handling of `is_ticket` and chatter, its hyperparameters (C, solver, `min_df`), its behaviour with 0 labels, and its owner metric are undefined. Where it writes decisions and overrides is not stated.
  - Arm B's "most similar" metric is unspecified (suggest TF-IDF cosine), and quotes inside examples are not stripped.
  - The staleness rule is said to use the same code path in three consumers (D 189), but no shared function is planned and arm D is untested.
* **Rationale & Recommendation:** Make the columns nullable or use a sentinel for D, and record arm B's example ids. Define one shared staleness function (for example in `ownership/labels.py`) with a test per consumer. Cut arm D if it is not cheap.

### M24. The no-tools and sandbox claims are overstated, the adversarial test cannot fail, and parts of the hardening are premature - Severity: Major
* **Reviewer Lens:** DES, IMP, ZOO, COM
* **Affected Scope:** P 92, 108, 197, 260, 263, 266; D R5, R6, 112, 214, 222
* **Discrepancy Description:**
  - `-s read-only` blocks writes, not reads. `CODEX_HOME`, which holds login tokens, is readable by an agent process.
  - A non-`agent_message` event is detected only after the tool has run, and a `reasoning` item might trip the rule falsely. Q1's bait set (2 or 10 tickets) is weak evidence.
  - `test_adversarial` uses the fake provider, whose proposer returns the incumbent's text plus a sentence, so the test can never fail. R5's mitigation rests on it. The 12-word test is also not aligned with the 40-character copy check.
  - Hardening (`O_NOFOLLOW`, symlink, `..` and subdirectory tests, a "file swapped between check and write" test, the lock, append-only triggers on 8 tables) defends against an attacker in the same trust domain. D 112 says that domain is unseparated, and the harness itself assembles the candidate.
* **Rationale & Recommendation:**
  - Pin `CODEX_HOME` permissions and add bait that tries to read it. Allow `reasoning` explicitly, and restate R5 and R6 residual risk honestly.
  - Run the adversarial test as an attended real-provider check, or restate it as testing the check code only.
  - Defer the lock, `O_NOFOLLOW`, the swap tests and the triggers to Future Improvements 1.

### M25. The dataset and set-construction specification is missing - Severity: Major
* **Reviewer Lens:** IMP, COM, STR
* **Affected Scope:** P 50, 61-65, 243; D 160, 188, 242
* **Discrepancy Description:**
  - Missing: the `spikes/bugzilla_fetch.py` output path, format and query parameters (the findings sampled by Bugzilla priority P1 to P3, not severity), page counts, the first-comment fetch and rate limiting, TF-IDF settings for near-duplicate removal, and set stratification (how the week's 30 tickets are chosen).
  - Set file names and schema are not given.
  - Merging areas under 300 bugs into `general` (P 61) breaks the "8 areas" assumption and can leave fewer than Q4's 6. The v2 split halves need 300 each too, and this is not stated.
  - One-component areas (`bookmarks-history`, `general`) cannot form the "Issues like <c1>, <c2>" description, and for them there is nothing to learn, contradicting D 160.
  - The severity mapping has no catch-all for `N/A` or `--` values.
  - The "Bugzilla priority" label collides with the mapped `P1` to `P3` values.
* **Rationale & Recommendation:** Add a fetch spec and set schema, a rule for single-component areas and a severity catch-all, and reconcile the area-count rules.

### M26. The triage prompt render contract is not specified - Severity: Major
* **Reviewer Lens:** IMP, COM
* **Affected Scope:** P 88, 97, 108
* **Discrepancy Description:**
  - The `{{...}}` substitution order is unspecified, so a ticket containing `{{AREAS}}` could re-substitute.
  - Arm B examples sit outside the triple quotes and are not stripped of them.
  - The system/user split is not given (see M10).
* **Rationale & Recommendation:** Specify a single-pass render and the escape rules.

### M27. Config key names are not exact, and the CLI is inconsistent - Severity: Major
* **Reviewer Lens:** IMP, STR, DES, COM
* **Affected Scope:** P 30, 215, 227, 231
* **Discrepancy Description:**
  - Several table cells pack several parameters together: `gate_alpha` with resamples and seed, `candidate_len_bounds`, `actor_mix`, `correction_delay_hours`, and `model/reasoning_effort/workers`.
  - `--set key=value` works across five config files, but key names and nesting are undefined.
  - The worker pool and its determinism, including DB write order, are assigned to no file.
  - The CLI uses `--arm A` in Stage 1 and `--arms A,B,C` in Stage 3. `--resume`, the experiment id and the fake-provider accuracy flag are undefined, and `FakeProvider` accuracy has no default although the Stage 1 smoke test needs at least one error.
  - No driver exists for the Stage 4 run of 5 seeds × 4 arms, and the runner takes a single `--seed`.
  - Id formats for override, label, run, promotion, call, episode and experiment are unspecified, though same-seed reproducibility (D 305) needs deterministic ids.
* **Rationale & Recommendation:** Give the YAML skeleton per config file, the full CLI, the Stage 4 command and the id formats.

### M28. The Pass Rule has no feasibility or power check - Severity: Major
* **Reviewer Lens:** ZOO, DES
* **Affected Scope:** D 198-206; P 196
* **Discrepancy Description:**
  - The Pass Rule requires an effect of at least 4 points on a pooled 750-ticket audit. The power derivation covers only the gate.
  - The drift moves answers only for the 6 `ui-chrome` components, about a quarter of tickets, and only about 1 label a week reaches the optimizer from them.
  - No pilot estimate shows the effect is reachable. The Stage 3 real episode is "non-headline".
  - The two-test comparison has no multiplicity note.
* **Rationale & Recommendation:** Use the Stage 3 pilot to estimate the C minus A effect and variance and record it in PREREG. State before the freeze that the experiment may be underpowered, or revisit the threshold.

### M29. The Stage 0 measurement pass/fail criteria are loose - Severity: Major
* **Reviewer Lens:** DES, COM, IMP
* **Affected Scope:** D 60, 238-243; F 13, 17; P 194, 204
* **Discrepancy Description:**
  - D 60 says a call "takes about 10 seconds on average". F 13 measured a bimodal 6 s or 48 s, with about 10 s being effective throughput at concurrency 2 to 4.
  - F 17's "32,000 calls is 60 to 90 hours" is arithmetically wrong at F's own throughput (81 to 127 hours). P 194's 75 to 117 hours is correct. P 204 copies F verbatim into `docs/research/STAGE0.md`.
  - The "8% repeat change" is 1 of 12 samples.
  - D 242 cites DSPy facts that are not in F.
  - The Q5 DSPy spike (about 200 calls, conditional plan amendments) is not needed for the research question.
* **Rationale & Recommendation:** Correct or mark F as superseded and link rather than copy. State the latency as throughput. Defer the DSPy spike, and report a confidence interval for the 8%.

### M30. The budget text has unexplained or inconsistent figures - Severity: Major
* **Reviewer Lens:** ZOO, STR, DES, COM
* **Affected Scope:** P 67, 193-196, 221
* **Discrepancy Description:**
  - "80 (incumbent re-scored on a new gate A)" in every run conflicts with gate A being fixed per policy version (D 20, 85) and `test_gate` reusing the incumbent score (P 261). "Gate version" is undefined. After a promotion the new incumbent already has a gate A score, so a re-score is needed only at the first post-drift run.
  - "Incumbent re-scored in 3 of 5 runs" is unexplained.
  - The 5 expected runs conflict with P 67's "roughly 3 before the drift and 3 after". The pre-drift period has only about 7 weeks at about 7 labels a week, so about 2 before and 3 after is more likely.
  - The sensitivity figure "about 14,800" is not derived (12,882 to 15,060 by reviewer arithmetic).
  - The label-yield paragraph (P 67) says "half of rank-2-or-higher persons at rank 3 or 4", but the roster has 3 of 5 (60%).
  - R4's "mistag rate varied in sensitivity runs" disagrees with one harsher human setting (D R8, P 193).
* **Rationale & Recommendation:** Derive each figure explicitly, correct the wording to "after a promotion or a drift", and align the runs count and the sensitivity statement.

---

## NITS

### N1. Heading hierarchy, terms and cross-references in the design - Severity: Nit
* **Reviewer Lens:** STR, COM
* **Affected Scope:** D 53, 80-94, 92, 94, 100, 112, 222, 234, 293; P 38, 204
* **Discrepancy Description:**
  - "Pass Rule", "Seniority rule", "Promotion gate" and "Rollback" are all H3 under "Architecture", though the Pass Rule is cited as "(Experiment Design)". "Metrics" at D 100 points to a bullet.
  - Terms used before definition or never defined: label, stream, incumbent, candidate, bundle, quarantine, setter, roster, chatter, seed, issue record, kill file, owner backup / out-of-office, and "Phase 1" (undefined alongside Stage and Scope).
  - "Goodhart effect" is defined but unused. "Draft 3", "review rounds", `concepts_brief.md`, `archive/`, "the two review reports" and "Scope 1 to 4 in earlier notes" are unexplained to a fresh reader, and P 48 and 69 carry review-round language.
* **Rationale & Recommendation:** Add a Terms row for each term, or define on first use. Delete the review-history references or make them self-contained.

### N2. `docs/research/STAGE0.md` duplicates the findings file - Severity: Nit
* **Reviewer Lens:** STR
* **Affected Scope:** P 204
* **Discrepancy Description:** It is said to hold "a copy of `docs/research/STAGE0_codex_findings.md`", which also carries the F 17 error.
* **Rationale & Recommendation:** Link instead of copying.

### N3. The design carries implementation-level detail - Severity: Nit
* **Reviewer Lens:** ZOO
* **Affected Scope:** D 190, 214, 222
* **Discrepancy Description:** `O_NOFOLLOW`, the 40-character copy check, the 5-second busy timeout and cosine 0.9 sit in a "what and why" document.
* **Rationale & Recommendation:** Move them to the plan.

### N4. The "tool name" list in the candidate check is undefined - Severity: Nit
* **Reviewer Lens:** COM, STR, DES
* **Affected Scope:** D 214; P 260
* **Discrepancy Description:** No list is given, so the check cannot be implemented exactly.
* **Rationale & Recommendation:** Name the list.

### N5. The label deriver and Triage read lists are incomplete - Severity: Nit
* **Reviewer Lens:** COM, STR
* **Affected Scope:** D 114-124
* **Discrepancy Description:** The Label deriver also needs `override_resolutions` and `team.yaml` for the roster rank, and Triage also reads `labels` for arm B. The component table omits both. The rollback script or file is not specified.
* **Rationale & Recommendation:** Complete the read lists.

### N6. Rollback and kill wording - Severity: Nit
* **Reviewer Lens:** STR, ZOO
* **Affected Scope:** D 222
* **Discrepancy Description:** Rollback is "the same operation" under a lock that checks `runs/KILL`, yet "reverts are never blocked by the kill switch". No plan file or test covers rollback, and no test covers `runs/KILL` across every episode root (CUJ 5).
* **Rationale & Recommendation:** Reconcile the wording and add or defer the test.

### N7. Gate minimum gain is dominated by alpha - Severity: Nit
* **Reviewer Lens:** STR
* **Affected Scope:** P 29, 196, 261
* **Discrepancy Description:** At p < 0.05 with 120 items and about 24 discordant, the net win needed is about 8 or more (about 6.7 points), already above `gate_min_gain` 4. The `test_gate` "fail on gain" case (14 wins vs 10 losses) also fails on p. Tie-breaking and zero-survivor behaviour in gate A (D 216) are unspecified.
* **Rationale & Recommendation:** Note the redundancy, or test a case where the gain bound binds. Specify the tie and zero-survivor behaviour.

### N8. Recovery metric weakness - Severity: Nit
* **Reviewer Lens:** DES
* **Affected Scope:** D 165
* **Discrepancy Description:** A 60-ticket window with ±3 points tolerance is noisy by construction, and the first 59 post-drift tickets include pre-drift tickets.
* **Rationale & Recommendation:** It is report-only, so state the limitation.

### N9. Labels cannot be retracted - Severity: Nit
* **Reviewer Lens:** DES, COM
* **Affected Scope:** P 140; D 183
* **Discrepancy Description:** Append-only `labels` cannot be retracted if the quiet window is later violated, for example by a contest resolved after 48 hours. The accepted noise is not stated.
* **Rationale & Recommendation:** State it (this overlaps M22).

### N10. Dependencies and environment - Severity: Nit
* **Reviewer Lens:** ZOO, STR
* **Affected Scope:** P 11
* **Discrepancy Description:** `scipy` has no stated use. Node and the Codex CLI version (0.166.0) are not in the dependency list, `.gitignore` contents are unspecified, and `--set` handling is not described.
* **Rationale & Recommendation:** List them or drop `scipy`.

### N11. Five YAML config files and a four-way `providers/` split are heavy - Severity: Nit
* **Reviewer Lens:** ZOO
* **Affected Scope:** P (config and `providers/` file lists)
* **Discrepancy Description:** About 40 parameters across five files, with `cache`, `budget`, `fake` and `codex_cli` modules, is heavier than needed. This is acceptable given the exactness goal.
* **Rationale & Recommendation:** Consider consolidating.

### N12. `max_output_tokens=200` is not passed on the Codex command line - Severity: Nit
* **Reviewer Lens:** COM, STR
* **Affected Scope:** P 97, 108
* **Discrepancy Description:** The parameter exists in the request but nothing enforces it (see M10).
* **Rationale & Recommendation:** Enforce it, or remove the parameter.

### N13. "Changed sentences" sentence-splitting is unspecified - Severity: Nit
* **Reviewer Lens:** IMP
* **Affected Scope:** P 233, 266
* **Discrepancy Description:** The report's "changed sentences" section has no splitting rule.
* **Rationale & Recommendation:** Specify it.

### N14. Test wording that is unclear - Severity: Nit
* **Reviewer Lens:** IMP
* **Affected Scope:** P 254, 258
* **Discrepancy Description:** `test_few_shot` ("a label inside the same ticket's own text is excluded") and `test_input` ("contains no `<email>` source text") are unclear.
* **Rationale & Recommendation:** Rewrite them.

### N15. Single-writer detail for `calls` DDL file - Severity: Nit
* **Reviewer Lens:** IMP
* **Affected Scope:** P 162, 174
* **Discrepancy Description:** The `calls` DDL sits in the same `schema.sql` listing as per-arm tables but is created in a different DB file (see M1).
* **Rationale & Recommendation:** State how the schema files split.

### N16. Owner reachability - Severity: Nit
* **Reviewer Lens:** STR
* **Affected Scope:** P 63
* **Discrepancy Description:** No area has both owner and backup in `{ben, dev}`, so `unassigned` is unreachable (see M6).
* **Rationale & Recommendation:** Fix the roster, or drop the case.

### N17. Scheduled-point parameters live only in the design - Severity: Nit
* **Reviewer Lens:** STR
* **Affected Scope:** D 163, 191
* **Discrepancy Description:** Audit read times and the "cost of rebuilding gate A" are not in the plan's parameter table or tests, and `unassigned` owner reporting is untested.
* **Rationale & Recommendation:** Add them.

### N18. Human model timing edge cases - Severity: Nit
* **Reviewer Lens:** DES, ZOO
* **Affected Scope:** P 65-66
* **Discrepancy Description:** The human model's draws are described both as `random.Random(seed)` and per decision in order (see M20).
* **Rationale & Recommendation:** Resolve with M20.

### N19. Whether `max_output_tokens` and claimed measurement terms - Severity: Nit
* **Reviewer Lens:** COM
* **Affected Scope:** D 60, 238
* **Discrepancy Description:** Terms such as latency, throughput and "cost of rebuilding gate A" are used loosely.
* **Rationale & Recommendation:** Define them once.

### N20. Out-of-office windows and `new_owner` on overrides - Severity: Nit
* **Reviewer Lens:** ZOO
* **Affected Scope:** P 63
* **Discrepancy Description:** The detail is never needed by the experiment (see M6).
* **Rationale & Recommendation:** Cut or defer.

### N21. `.gitignore` and Bugzilla naming collision - Severity: Nit
* **Reviewer Lens:** COM
* **Affected Scope:** P 61; F 21
* **Discrepancy Description:** The mapped values `P1` to `P3` collide with Bugzilla's `priority` field. The findings sample was drawn by Bugzilla priority P1 to P3, which may bias severity coverage.
* **Rationale & Recommendation:** Rename the mapped field or note the bias.

### N22. Q5 DSPy dependency statement - Severity: Nit
* **Reviewer Lens:** ZOO, STR
* **Affected Scope:** D 242, 282
* **Discrepancy Description:** The DSPy fact is stated without a source (see M29), and `ModelProvider` (Alt 6) has no signature (see M10).
* **Rationale & Recommendation:** Resolve with M10 and M29.

---

## Checks that passed (independently confirmed by reviewers)

- Call budget: 512, 566, 3,908, 5,832, 29,160 and 5,106 per seed all reconcile. Expected 25,530. Wall-clock 75 to 117 hours.
- Gate power figures (62%, 25%, 5%, 26%) and the `test_gate` fixtures.
- 2027-01-04 is a Monday, out-of-office weeks 5 to 6 map to 2027-02-01 through 2027-02-14, and 8 areas in v1 and 9 in v2 with all 6 `ui-chrome` components preserved.
- ⌈0.8n⌉ = 4 for both n = 4 and n = 5, so scale-down step 3 is consistent with the Pass Rule.
- Every test file in the matrix appears in a stage file list (29 files: 13 in Stage 1, 5 in Stage 2, 10 in Stage 3, 1 in Stage 4).
- Heading levels, table column counts and code fences are well formed, and section pointers from the design into the plan resolve.
- Measurements the design quotes for Q1 to Q3 match F, apart from the latency and wall-clock wording in M29.
