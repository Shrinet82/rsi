# Goldfish Review Report (Round 2)

**Target:** `/home/shrinet82/projects/RSI/design_draft.md` (`L1-L525`, Draft 2)

Five fresh reviewers each judged the document cold, with no prior findings and no GoldfishContext. No code exists yet. Findings are deduplicated across reviewers. Where several reviewers reported the same gap, the Reviewer Lens field lists all of them.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-implementation-readiness` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |

**Severity counts (consolidated): 6 Blockers, 29 Majors, 14 Nits.**

**Tension to resolve first.** `egm-zoom-out` and `egm-structural` say the document is too detailed for a design (DDL, file inventory, test matrix) and too large in scope. `egm-implementation-readiness` says it is not detailed enough to implement (data contents, contracts, exact file lists). Both can be right if the document is split. Keep a short design (question, arms, trust boundaries, gate, invariants) and move implementation detail to a companion implementation plan that closes the Blockers below. The Blockers marked "implementation plan" below apply to that companion document.

## Prioritized Findings (Blockers -> Major -> Nits)

### B1. Headline success criterion and audit schedule are defined in conflicting ways - Severity: Blocker
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-comprehension`, `egm-structural`
* **Affected Scope:** `L48`, `L60`, `L97`, `L208`, `L212`, `L434`, `L456`, `L469-L470`
* **Discrepancy Description**: Motivation and G3 say arm C must beat both controls by at least 4 points "after each drift". The Pass rule (L456) uses the mean of the two post-drift audits plus the final audit, wins on at least 4 of 5 seeds, and the same sign in every sensitivity setting. CUJ 4 reads the audit set "at the drift boundary", which is ambiguous: before the drift it is not post-drift, and right after it (given the 1-week freeze and the 15-label trigger) no arm has adapted. The final 300-ticket pool is "read exactly once" at the end of Stage 4 (L212), but the pass rule needs a per-arm, per-seed final audit, and the headline is said to run in Stage 3 (L469) and be written in Stage 4 (L470). "Final audit" may mean the end-of-episode read or the 300-ticket pool. The scale-down order can cut primary seeds to 3, which leaves "4 of 5" undefined. Resampling only 5 seed clusters in the bootstrap is unreliable, and each sensitivity setting has only 3 seeds. L212 says the audit set is "needed for repeated seeds", while L208 says the seed controls which tickets fill each set.
* **Rationale & Recommendation**: State one pass/fail definition in `experiment/PREREG.md` and have Motivation, G3 and the CUJs point to it. Specify audit read times relative to drift (in simulated weeks) and the policy version used. Say whether audit pools are per-seed or global, what "once" means across arms, seeds and settings, and which stage owns the headline computation. Define the reduced-seed rule. Replace or justify the 5-cluster bootstrap, for example with a per-seed paired comparison and a sign test.

### B2. The simulator's data content is not specified - Severity: Blocker (implementation plan)
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** `L183`, `L440-L442`, `L467` (`sim/policy.py`, `sim/tickets.py`, `sim/human.py`)
* **Discrepancy Description**: The 8 simulated areas are never listed (only `billing`, `payments`, `platform`, `security` appear). The Bugzilla component to area mapping is not given, and Firefox and Core components do not obviously include "billing". The area-to-owner table, the roster (names, ranks, who is the admin actor), the owner of the new `payments` area and the new owner of `platform` are missing. Drift 1 "moves 3 components" without naming them. Drift 2 makes "all `security` tickets" P1 without saying how a ticket counts as security. There is no policy file path or format, no internal ticket record schema, and no source for the 2 chatter messages per week.
* **Rationale & Recommendation**: Enumerate the areas, the mapping (or a deterministic generation rule), roster, both drift edits, file paths and formats under `data/`, the ticket schema and the chatter corpus. Explain how invented area names relate to Bugzilla components, so the model can see why a component belongs to an area.

### B3. Prompt, proposer-template and optimizer-gateway contracts are missing - Severity: Blocker (implementation plan)
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L140`, `L178`, `L216`, `L218`, `L412`, `L448`, `L467`, `L469`
* **Discrepancy Description**: `prompts/baseline.md` has no specified structure. The proposer templates only have a described purpose. The candidate check "placeholders only" never defines the placeholder set or syntax, and the same gap affects how the area list is "filled in at run time". Step 3 asks for "a different temperature or instruction variant", but nothing says Codex exposes temperature and the variants are undefined. The unix-socket protocol (path, owner, mode, framing, serialization, mapping to `ModelRequest`) is absent, and there is no optimizer-side client file. The way the model signals `needs_human`, the request size limit and `max_output_tokens` have no values.
* **Rationale & Recommendation**: Give the prompt skeleton with named placeholders, the template text or a precise outline, the three variants, the wire protocol and the limits.

### B4. The file boundary is not an enforceable allowlist - Severity: Blocker (implementation plan)
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-structural`
* **Affected Scope:** `L466-L472`, `L474`, `L494`
* **Discrepancy Description**: Stage 1 uses the glob `config/*.yaml`. The tables list only files created, not files modified (for example `sim/runner.py`, `triage/core.py` for arm B injection, `db.py`, `pyproject.toml`). Test files, fixtures and the 20-ticket adversarial set have no paths. Pieces with no file include: the improvement-run orchestrator, gate-set and audit-set builders, the dataset builder with dedup, arm A/C wiring, the isolation setup script, the optimizer-side gateway client, and the `.gitignore` and `data/`, `state/`, `quarantine/` layout. Conditional branches (DSPy files, container fallback, Mendeley loader, synthetic generator, interleaved runner) are not covered, and Stage 6 says "slack or discord".
* **Rationale & Recommendation**: Give exact created and modified lists per stage with no globs. For conditional branches, amend the plan with exact files after Stage 0. Mark Stages 5 and 6 out of the implementation allowlist or pin them.

### B5. The schema and decision table cannot express the authority rules or label derivation - Severity: Blocker (implementation plan)
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-design`, `egm-comprehension`
* **Affected Scope:** `L189-L202`, `L240-L291`, `L86`, `L103`
* **Discrepancy Description**: The rule needs the identity of the last setter and a change history (the "changed twice in 24 hours" count), but `decisions` stores only `set_by_rank`. Resolution of a contested override has no column or record, and `overrides.outcome` has no resolved state. A contested override against rank 4 can never be resolved because nobody outranks it. The simulator's resolver is unspecified (the dashboard is Stage 4). How an override (including an owner-only one) yields `final_area` and `final_priority`, and how stacked overrides on one ticket resolve, is undefined. "Actor is the area owner" does not say original or current owner, or at override time. Append-only is claimed for the "ledger", but `runs.status` and `calls_used` need updates, and mutable `decisions` columns are not identified. The revert blacklist has no storage, `meta.json` has no schema, and the status enums for `runs` and `calls` are missing.
* **Rationale & Recommendation**: Add `set_by_actor` or an ordered change log, a resolution record, a rule for rank-4 contests, the override-to-label derivation, blacklist storage, the `meta.json` schema, and an explicit list of tables with append-only triggers. Add tests for each case.

### B6. The meta level (G5, Stage 5, Q8, "recursive") cannot be understood from the document - Severity: Blocker (scope note: blocks nothing in Stages 0-4)
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** `L10`, `L62`, `L338`, `L458`, `L471`
* **Discrepancy Description**: The document does not say what "editing the optimizer's own instructions" edits (presumably `proposer_*.md`), who edits it, what the "frozen proposer" baseline is, what "6 unseen episodes" means (new seeds, drift schedules or data), or how the gate, trust boundaries and allowlist apply at this level. The project's name rests on this stage.
* **Rationale & Recommendation**: Either add a short Stage 5 subsection (object, editor, baseline, episodes, safety boundary) or move Stage 5 to Future Improvements and drop "recursive" from the title and Overview.

### Optimizer read set contradicts itself; set definitions disagree with the body - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-structural`, `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** `L28`, `L89`, `L135`, `L212`, `L216`, `L308`, `L442`
* **Discrepancy Description**: The Components table says the optimizer reads "optimizer input file only", which holds only per-label rows. Step 2 of the proposer needs the active prompt and the templates. The glossary says the optimizer sees the seed set, which is not in the file, and CUJ 3 requires the seed set to exist but nothing consumes it for arm C. The glossary says three disjoint sets, while the body adds gate A/B, a pre-audit pool and a final audit pool (the pre-audit pool is missing from the Parameters "Sets" row). It is unclear whether each run sees all eligible labels or only new ones (`labels.used_in_run` is a single value).
* **Rationale & Recommendation**: List exactly what `rsi_opt` may read and how each item reaches it. Reconcile the glossary and Parameters with every set used.

### Seed set, old labels and arm B's example pool go stale after drift - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** `L28`, `L186`, `L202`, `L207`, `L263`, `L442`
* **Discrepancy Description**: Only gate sets and the audit set are rebuilt at drift. The seed set, pre-drift labels and arm B's retrieval pool keep old-policy answers. Arm C's optimizer would be taught the old mapping and arm B would retrieve contradicting examples, which confounds the comparison and recovery metric. `decisions` and `labels` have no `policy_version`.
* **Rationale & Recommendation**: Add `policy_version`. State whether pre-drift labels and the seed set are discarded, relabeled or kept, identically in all arms, and whether relabeling counts as an oracle leak.

### Isolation can be bypassed through the gateway (confused deputy) - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L131`, `L140`, `L331`, `L411`, `L490`
* **Discrepancy Description**: The gateway forwards optimizer-controlled text (including untrusted ticket excerpts) to Codex running as the main user. A "read-only sandbox" still permits reads, so a request that asks the model to read and return a gate, audit or token file defeats mode 700. Q1 tests only benign classifications and the R6 test checks direct reads only. The triage service has the same exposure. Network egress for `rsi_opt` is not restricted. R6 "Low" is not justified.
* **Rationale & Recommendation**: Run Codex in an empty working directory with no tools. Add an adversarial Q1 and Stage 3 test that tries to read protected files through the gateway. If Codex cannot be locked down, use an API-key provider on the optimizer path, and re-rate R6.

### Time-of-check/time-of-use gap in the promoter allowlist - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L230`, `L426`
* **Discrepancy Description**: `rsi_opt` can write to `quarantine/` at any time. The promoter checks `realpath`, then reads and writes later, so a swap in between bypasses the symlink, URL and 40-character-copy checks.
* **Rationale & Recommendation**: Open once with `O_NOFOLLOW`, run all checks on those bytes and write the bundle from the same bytes, or move the file into a promoter-owned directory first.

### Learnability and ceiling of the task are asserted, not measured - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L182-L183`, `L334`, `L468`
* **Discrepancy Description**: "Learnable from the text" is unbacked. Bugzilla priority is noisy and mostly P3, and dropping P4/P5 adds selection bias. Q4 checks terms and counts only, and Stage 2 checks only an 85% ceiling. No majority-class floor or supervised ceiling is measured.
* **Rationale & Recommendation**: Add Stage 0 measurements of the majority-class floor and a TF-IDF plus logistic-regression ceiling, and require a floor on baseline accuracy as well as the ceiling.

### Controls are weak, and the key non-LLM baseline is missing - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L24`, `L207`, `L468`, `L521`
* **Discrepancy Description**: The baseline prompt is hand-written by the author who designs the policy (leakage or a deliberately poor start). Arm B has an untuned k = 8. A hand-tuned few-shot arm and a compute-matched control are deferred, but they make "C beats B" meaningful. There is no classical classifier baseline on the same corrections.
* **Rationale & Recommendation**: Add the classical classifier, define how and by whom the baseline prompt is written and frozen, and either promote a tuned arm B into the primary comparison or record the limit in the success criterion.

### Staged execution conflicts with interleaving and the Stage 2 exit check is ambiguous - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`
* **Affected Scope:** `L209`, `L406-L407`, `L468-L469`
* **Discrepancy Description**: Arms A and B run in Stage 2 and arm C weeks later in Stage 3, while R2 says arms must be interleaved if the model cannot be pinned. It is not said whether A and B are re-run for the headline or budgeted twice. Which runner (interleaved or not) is built first is open, and "baseline joint accuracy <= 85%" does not name the arm, window, or what "stop and rethink" means.
* **Rationale & Recommendation**: State that A and B are re-run alongside C for the headline (and budget it), or label Stage 2 outputs non-headline. Define the Stage 2 check precisely.

### No label-yield estimate, so the loop may rarely get to act - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L52`, `L89`, `L186-L187`, `L202`, `L434`, `L444`
* **Discrepancy Description**: Labels need a correction (70% of errors), reason `bot_wrong`, an eligible actor, and 48 quiet hours, on 40 tickets a week. A run needs 15 labels and a week. The drift at week 14 may leave room for one run. "About 5 runs" is not derived.
* **Rationale & Recommendation**: Add a worked per-week yield estimate and expected runs before and after each drift, and adjust triggers or stream length if the loop cannot act twice per drift.

### Gate power is probably below its own target, and the power and null tests are undefined - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** `L211`, `L222-L226`, `L468-L469`, `L488`
* **Discrepancy Description**: A +4 point gain at p < 0.0167 on 120 items, then p < 0.05 on gate B, may accept a true +8 candidate well under 50% of the time. "Known-better prompt" and "random edit" are undefined, so the power and null tests cannot be reproduced. A real-provider null test of 200 candidates costs about 24,000 calls. The fixture "+8 net wins" lacks discordant-pair counts. PREREG is frozen before any Stage 3 run, but the power check (a Stage 3 item) may revise thresholds. "Revisited" has no procedure or limit. The p-value definition and bootstrap seed are unspecified.
* **Rationale & Recommendation**: Put an analytical power curve (effects of 4, 6 and 8 points) in the design, define the test inputs, separate threshold calibration (before the freeze) from the confirmatory run, and state which document wins before PREREG exists.

### Gate sets are reused across runs, weakening winner's-curse protection - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L222-L225`, `L376`, `L408`
* **Discrepancy Description**: Gate A and B stay fixed for a whole policy version across several runs, so each promoted prompt is selected on both and later candidates rewrite it. Alt 6 rejects a single holdout for exactly this reuse. Confirmation at p < 0.05 has no family-wise control across runs. With about 15 items per area, the per-area guard applies to few areas and may reject falsely.
* **Rationale & Recommendation**: Rotate gate B per run from a larger pool, apply a correction across runs, or state and bound the limit with an audit-set check of selection inflation. Revisit the per-area guard.

### Call budget arithmetic is wrong and the scale-down order breaks other rules - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** `L333`, `L434`, `L441`, `L455-L456`
* **Discrepancy Description**: Arm C is 800 + 5 x 600 = about 3,800, not 3,000, so a seed is about 7,200, not 6,400 (and the sums do not obviously include arm C's stream calls). The Parameters table lists four sensitivity settings but the budget uses two (about 77,000 to 85,000, not 38,000). Gate rebuilds, the 300-ticket final pool, the pre-audit pool, Stage 2, Stage 5 and chatter messages are not budgeted. Q3's 100 calls cannot reveal a weekly cap. Scale-down step 3 (15 weeks) places the second drift next to the end, step 4 breaks comparability with Stage 2, and step 5 (3 seeds) contradicts "4 of 5".
* **Rationale & Recommendation**: Recompute from the Parameters table with the derivation shown, pre-specify the adjusted pass rule for each scale-down, and use a multi-day usage probe.

### Per-arm, per-seed state isolation is undefined - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** `L138`, `L149`, `L209`, `L230`, `L234`, `L449`
* **Discrepancy Description**: One `prompts/ACTIVE`, `team.yaml`, `state/KILL`, `quarantine/` and database serve 3 arms x 5 seeds (and interleaved weeks). Arm C moves `ACTIVE` and admin edits mutate `team.yaml`. The relation between `baseline.md` and bundle `0001`, and what the kill switch covers, are unstated.
* **Rationale & Recommendation**: Define a per-(arm, seed) state root, its lifecycle and reset, and the kill switch's scope.

### Stage ordering mismatches tests and the code that exists - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-implementation-readiness`, `egm-design`
* **Affected Scope:** `L466-L470`, `L483`, `L505`
* **Discrepancy Description**: The Stage 1 cache test expects `BudgetExceeded`, but `CallBudget` arrives in Stage 3. The smoke test runs `--arm C` and expects a label, but arm C and `labels/store.py` are Stage 3. `audit_reader.py` is built in Stage 2 and tested in Stage 3. The fake provider's behavior is never specified. Files such as `tests/`, `docs/research/RESULTS.md`, and the `data/`, `state/`, `quarantine/` directories are missing from stage lists.
* **Rationale & Recommendation**: Re-slice so each stage is buildable and testable on its own, assign the smoke test to a stage, and specify the fake provider.

### Ownership drift is handled two incompatible ways - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-design`
* **Affected Scope:** `L97`, `L109`, `L175-L176`, `L187`, `L441`, `L443`
* **Discrepancy Description**: CUJ 4 has the admin apply roster and area changes the same simulated day (an oracle). CUJ 6 has the admin approve proposals after 1 week, and L176 says the loop plays no part in ownership. If the week-14 owner change is applied same-day, the proposal generator is never exercised. The scripted human is described as correcting bot errors in area and priority, so nothing makes owner-only reassignments that the 5-overrides trigger needs. No proposal metric makes CUJ 6 testable.
* **Rationale & Recommendation**: Choose one route per drift type, define human behavior for owner-only errors, and add a proposal metric (time to correct owner, precision).

### The scripted human is too thin to implement, yet label supply depends on it - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** `L186-L187`, `L202`, `L451`
* **Discrepancy Description**: Who corrects (actor, rank), the delay, how priority-only and area-only errors are corrected, and how non-error reassignments choose tickets and targets are not stated. Label eligibility and the 15-label trigger depend on this distribution.
* **Rationale & Recommendation**: Add the actor-selection and delay model and the final-label rule.

### Terminology collisions and terms used before they are defined - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`
* **Affected Scope:** `L4`, `L10`, `L31`, `L34-L40`, `L88-L90`, `L283`, `L323`, `L357`, `L460`, `L514`, `L525`
* **Discrepancy Description**: "Scope 1-4" (original idea) and "Stage 0-6" (build plan) are parallel numberings with different meanings (Scope 2 is the wiki, Stage 2 is baselines). "4a" and "4b" are undefined. Stages are used from L10, but defined at L460. "Run" is reserved for an improvement run (L90), but the `runs` table has `arm` and `seed` (an episode) and L323 writes episode position there. "Goldfish review", "EGM", "the brainstorm step", "original Scope 3 text", "drift freeze", "quarantine", "admin writer", "login store", "verified labels" and "Shipyard" are undefined or defined late. "Seed" means both a set and a random seed.
* **Rationale & Recommendation**: Rename one numbering scheme, add a one-line Scope-to-Stage mapping and a short stage roadmap in the Overview, split `runs` into `episodes` and `improvement_runs`, and define each term at first use.

### Component permissions table disagrees with the diagram and schema - Severity: Major
* **Reviewer Lens:** `egm-comprehension`
* **Affected Scope:** `L127-L138`, `L149-L152`, `L216`, `L410`
* **Discrepancy Description**: The authority checker writes `overrides` in the diagram and CUJ 2, but no component is listed as writing `overrides`, `runs` or the blacklist. The promoter reads only quarantine and gate sets, yet the 40-character copy check needs ticket text.
* **Rationale & Recommendation**: Reconcile table, diagram and schema.

### Gateway scope, the call cap and the provider/cache contract are unclear - Severity: Major
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`, `egm-design`
* **Affected Scope:** `L131-L132`, `L154`, `L277-L282`, `L310-L323`, `L453`, `L483-L484`
* **Discrepancy Description**: The cap is "800 optimizer calls per run" but optimizer calls are about 6 and a run costs about 600, mostly promoter scoring that goes direct to the provider, not through the gateway. `CallBudget.charge` has no per-caller limits. `ModelRequest` has no `repeat_index` and no temperature, `request_hash` fields are undefined (it must include model, Codex version and prompt hash, or a cache hit can mask a model change), `ModelResponse`, `OverrideEvent` and `ProviderError.kind` are undefined. `ProviderPaused` is raised on cap reached while the test expects `BudgetExceeded`. Retry exists at both triage (once) and provider (once) with no precedence.
* **Rationale & Recommendation**: State who is capped, who is metered, each call's path, and complete the interface types.

### Stage 0 decision rules lack thresholds, and Open Questions contradicts itself - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-structural`
* **Affected Scope:** `L327-L338`, `L466`
* **Discrepancy Description**: Q1 (valid-JSON rate), Q2 (agreement), Q3 ("fits") and Q5 ("running") have no numeric pass criterion, and Q1/Q5 "no" branches are unordered or unnamed (model, GEPA vs MIPROv2). L327 says every question is answered in Stage 0, but Q7 is "not answerable in the simulator", Q8 is answered after Stage 3, and the Stage 0 exit covers Q1 to Q6 only. Q7's yes/no cells do not parse.
* **Rationale & Recommendation**: Add numeric thresholds and an ordered fallback, and split Q1-Q6 (Stage 0 gates) from Q7-Q8 (deferred, with the answering stage named).

### Alt 8 is not a rejected alternative - Severity: Major
* **Reviewer Lens:** `egm-structural`, `egm-zoom-out`
* **Affected Scope:** `L384-L388`
* **Discrepancy Description**: "Reason for Rejection: Not rejected outright. Q5 decides." duplicates Q5 and breaks the Alternatives rule.
* **Rationale & Recommendation**: Move it to Open Questions or reframe it with a real rejection reason.

### The isolation setup is not actionable - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L140`, `L411`, `L466`, `L490`
* **Discrepancy Description**: No user creation steps, no launch method (for example sudo configuration), no way to make the Python environment readable to `rsi_opt` while data stays unreadable, no socket permissions, and no container runtime or files for the fallback. The `rsi_opt` tests depend on all of this.
* **Rationale & Recommendation**: Add the setup procedure and the files that implement it.

### Test matrix gaps against stated requirements - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L476-L497`
* **Discrepancy Description**: No rows for `sim/human.py` rates, `arms/few_shot.py`, `experiment/metrics.py` (joint accuracy, false-positive rate), the CUJ 3 trigger and freeze, recovery-metric computation, `ownership/admin.py` and the `team.yaml` write invariant, CUJ 6 approval timing, `optimizer/propose.py` candidate checks, `state/kill.py` and `config.py`. CUJ exits ("CUJ 3 to 7 pass") have no mapped tests. Some expectations are non-verifiable ("needs_human or valid area", "flagged in the report"). The 20 adversarial tickets have no source.
* **Rationale & Recommendation**: Add the rows and make every expected value checkable.

### Live revert and promotion details are undefined - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L103`, `L224`, `L230`, `L452`
* **Discrepancy Description**: "Override rate" (all overrides or `bot_wrong` only, per ticket or decision), the evaluation trigger, handling of promotions inside the previous window, the lock file path, the bundle-id rule, candidate naming, and whether a failed best candidate falls back to the next-best are not stated.
* **Rationale & Recommendation**: Define each, or defer the live revert (see the YAGNI finding).

### Dependencies are incomplete and unpinned - Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L241`, `L474`
* **Discrepancy Description**: `'d_' || ULID` needs a ULID library, and the Bugzilla HTTP client is not listed. Versions are "pinned in `pyproject.toml`" but not given. The DSPy claim is unverifiable from the document.
* **Rationale & Recommendation**: List all dependencies, record the DSPy check as a Stage 0 item.

### Scope is larger than the research question needs (YAGNI) - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** G2, G4, G5, G6; CUJ 6, 7, 8; `L123-L138`, `L189-L202`, `L469-L472`
* **Discrepancy Description**: The proposal generator (same in all arms, so it cannot affect the comparison), the seniority state machine, the dashboard, Stage 5 and Stage 6 do not serve the research question.
* **Rationale & Recommendation**: Reduce the first build to the simulator, triage bot, gate, three arms and audit reader. Defer proposals, dashboard, live revert, Stage 5 and Stage 6 to Future Improvements, or state why each is needed for a measured result.

### Security apparatus is heavy for a local, attended simulation - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** G4, `L127-L140`, `L230`, `L425-L426`, R5-R9, `L490`
* **Discrepancy Description**: A separate Linux user, socket gateway, mode-700 files, promotion lock and realpath allowlist protect no real data or credentials beyond the author's own login. The defensible core (optimizer returns text, only the promoter moves the pointer) can be enforced by process structure.
* **Rationale & Recommendation**: Defer OS-level isolation to when real credentials or tickets exist, or state in Goals that isolation is itself part of the demonstration. This conflicts with the confused-deputy finding: if isolation stays, it must be hardened as described there.

### The document drops into implementation detail - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-structural`
* **Affected Scope:** `L216`, `L230`, `L240-L289`, `L297-L321`, `L426`, `L428`, `L434`, `L467`, `L469`, `L476-L497`
* **Discrepancy Description**: Full DDL, rename-then-lock mechanics, busy timeouts, per-file inventories, call-count arithmetic and the test matrix bury the core spec in 525 lines and are maintained in two places.
* **Rationale & Recommendation**: Keep entity-level data model and invariants in the design, and move DDL, file inventory, test matrix and budget arithmetic to a companion implementation plan (which also closes B2-B5).

### Parameters are duplicated across sections despite a "single authoritative table" - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-structural`
* **Affected Scope:** `L48`, `L62`, `L89`, `L97`, `L103`, `L222-L225`, `L410`, `L436`, `L444`, `L452`, `L456-L458`
* **Discrepancy Description**: CUJs and prose restate numbers (4, 0.0167, 120, 15, 60, 70%) that Parameters is meant to own, and at least one pair already diverges (see B1). Numeric constants are fixed with no empirical basis (see the gate power finding).
* **Rationale & Recommendation**: Reference parameter names in the CUJs and keep values in one place.

### Reuse of Shipyard and libraries is not specified - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L132`, `L216`, `L218`, `L267-L289`, `L514`
* **Discrepancy Description**: The document says the Codex-login and separate-user pattern is "reused" but does not say which Shipyard modules are vendored, imported or rewritten, though Stage 1 lists new `providers/codex_cli.py`. The custom response cache and call log reimplement standard caching. The three-step proposer is specified in detail before Q5 is answered.
* **Rationale & Recommendation**: Name the Shipyard modules to reuse and how, consider a standard cache wrapper, and describe the proposer only as an interface until Q5 is answered.

### Project title over-claims recursion - Severity: Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L1`, `L10`, G5
* **Discrepancy Description**: "RSI Agent" still asserts recursion that the document says is earned only if Stage 5 passes.
* **Rationale & Recommendation**: Title it "gated self-improvement loop" now.

### Alternatives list is padded - Severity: Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L366-L370`, `L384-L388`
* **Discrepancy Description**: Alt 5 and Alt 8 are not genuine design forks.
* **Rationale & Recommendation**: Trim to real forks (traffic source, data source, gate design, ownership split).

### Misplaced content and H2 naming - Severity: Nit
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** `L123`, `L293-L310`, `L426`, `L474`
* **Discrepancy Description**: "Technical Plan (Architecture)" differs from the standard's "Proposed Architecture". Issue record, `team.yaml`, optimizer input file and Interfaces are bold lead-ins, not headings. The allowlist algorithm sits under NFRs, Interfaces under Data Model, and the Python/uv paragraph has no heading.
* **Rationale & Recommendation**: Rename and re-home these.

### Citations are missing or unverifiable - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-comprehension`
* **Affected Scope:** `L218`, `L357`, `L369`, `L474`, `L514`
* **Discrepancy Description**: Alt 5 ("No documentation found") has no source, Shipyard, Codex CLI, DSPy, GEPA/MIPROv2 and Bugzilla lack links, "3.5.0 was installable on Python 3.10 during review" cannot be checked, and the Alt 3 claim could not be verified.
* **Rationale & Recommendation**: Add links, and re-verify the Alt 3 claim.

### Mermaid diagram is incomplete - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-design`
* **Affected Scope:** `L142-L167`
* **Discrepancy Description**: It omits the chat reply path, the admin writer to `team.yaml`, the dashboard, and the revert monitor (a DB to promoter edge). The trust table omits the promoter's DB reads and its model calls for gate scoring.
* **Rationale & Recommendation**: Add them or note the omission.

### Housekeeping in header, risks and budget - Severity: Nit
* **Reviewer Lens:** `egm-structural`, `egm-zoom-out`
* **Affected Scope:** `L4`, `L6`, `L418`, `L434`, `L440`
* **Discrepancy Description**: The status line describes review history. R13 residual risk is "n/a". The budget omits the 40 chatter messages. A single approver is listed for a design with security-sensitive controls.
* **Rationale & Recommendation**: Fix or state the choice.

### Redaction and 40-character copy check are under-specified - Severity: Nit
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L308`, `L448`
* **Discrepancy Description**: "Number runs" has no length threshold, the email and URL regexes are not given, and the corpus and normalization for the 40-character check are not stated.
* **Rationale & Recommendation**: Specify them.

### Edge cases left undefined - Severity: Nit
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L202`, `L304`
* **Discrepancy Description**: Owner and backup both out of office has no outcome.
* **Rationale & Recommendation**: Define it.

### Recovery metric lacks censoring and a pre-drift window - Severity: Nit
* **Reviewer Lens:** `egm-comprehension`, `egm-implementation-readiness`
* **Affected Scope:** `L97`, `L457`
* **Discrepancy Description**: No rule for runs that never recover, and the pre-drift level window is undefined.
* **Rationale & Recommendation**: Define censoring at episode end and the window.

### Proposer diversity relies on a temperature field that may not exist - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L216`, `L313-L322`
* **Discrepancy Description**: `ModelRequest` has no temperature and Codex CLI may not expose one.
* **Rationale & Recommendation**: Specify diversity by instruction variant or repeat index.

### Kill switch and live revert interaction is not stated - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L103`, `L232-L234`
* **Discrepancy Description**: It is not said whether `state/KILL` blocks a revert, which is a safety action.
* **Rationale & Recommendation**: State that reverts remain allowed.

### Append-only claim scope - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L238`, `L425`
* **Discrepancy Description**: Triggers can be dropped by any main-user service, so "enforced by file permissions or tests" holds only against `rsi_opt`.
* **Rationale & Recommendation**: State the scope.

### Week-14 "security P1" rule resembles the injection class R5 warns about - Severity: Nit
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** `L410`, `L441`
* **Discrepancy Description**: A narrow trigger rule that legitimately passes the gate is indistinguishable in the report from an injected one.
* **Rationale & Recommendation**: Say how the report tells them apart.

### Small data-model and set-definition gaps - Severity: Nit
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-comprehension`
* **Affected Scope:** `L28`, `L230`, `L442`, `L467`, `L485`
* **Discrepancy Description**: Stage 1 creates bundle `0001/prompt.md` but no `meta.json`. The Sets row says "distinct tickets" but not that stream tickets are disjoint from the sets, and the test covers set-to-set only. "Seed" is overloaded, and no example prompt with placeholders is shown.
* **Rationale & Recommendation**: Fix each and consider renaming the seed set.

## Overall Verdict

**Not ready to start implementation.** Blockers: (B1) the headline success criterion and audit schedule conflict; (B2) the simulator's areas, mapping, roster and drift edits are unspecified; (B3) prompt, template and gateway-protocol contracts are missing; (B4) the file boundary is not an exact allowlist; (B5) the schema cannot express the seniority rule or label derivation; (B6) the Stage 5 meta level is undefined (it can be deferred without blocking Stages 0-4). The 29 Majors, especially stale post-drift labels, the optimizer read set, budget arithmetic and the confused-deputy isolation gap, should be addressed with them.
