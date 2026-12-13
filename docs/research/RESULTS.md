# RESULTS: Stage 4 headline run (primary seeds 1 to 5)

Run 2026-12-12 from git tag `prereg-v1` (freeze guard accepted), real Bedrock (Nova Lite classifier, Mistral Large 3 proposer, temperature 0). Commands are in `PROJECT_STATE.md`. All 5 seeds complete; none incomplete. Seed 2 paused once (Bedrock throttling, `usage_cap`) and was resumed with `--resume`, no other change.

## Verdict: **FAIL**

The prediction "a prompt rewritten from human corrections and promoted through the gate beats both the frozen prompt (A) and the frozen prompt with retrieved examples (B)" was **not supported**.

Post-drift audit, joint accuracy (area + priority + owner all correct), 150 tickets per seed:

| quantity | value | needed |
| --- | --- | --- |
| mean C − A | **+2.0 points**, interval −1.2 to +5.2, p = 0.114 | at least +4, p < 0.05 |
| mean C − B | **−1.1 points**, interval −2.4 to +0.3, p = 0.946 | at least +4, p < 0.05 |
| seeds where C beat both A and B | **0 of 5** | at least 4 of 5 |

All three conditions failed (mean gain, significance, seed fraction).

Per seed (audit post-drift, percent):

| seed | A | B | C | C − A | C − B | C attempts promoted |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 38.7 | 38.7 | 33.3 | −5.4 | −5.4 | 1 of 6 |
| 2 | 34.7 | 34.0 | 34.0 | −0.7 | 0.0 | 0 of 6 |
| 3 | 34.7 | 41.3 | 41.3 | +6.6 | 0.0 | 0 of 6 |
| 4 | 34.0 | 38.7 | 38.7 | +4.7 | 0.0 | 0 of 6 |
| 5 | 34.7 | 39.3 | 39.3 | +4.6 | 0.0 | 0 of 6 |

## What the numbers say

- **The rewriting loop added nothing measurable beyond retrieved examples.** On seeds 2 to 5 no candidate passed the gate, so C ran with the baseline prompt and B's retrieval and scored exactly what B scored. The only promotion (seed 1) did not help: C scored 5.4 points below B on that seed's audit (over the whole stream C was ahead of B, 37.7 vs 36.7, so the audit gap is within noise).
- **Retrieved examples help; B beat A on the whole stream on every seed** by 4.0 to 6.3 points (stream accuracy: A 32.7 to 37.1, B 36.7 to 41.7). On the 150-ticket audit B beat A on 3 of 5 seeds (by 4.6 to 6.6), tied on seed 1 and was 0.7 lower on seed 2.
- **C − A is positive on average (+2.0) only because C includes B's examples.** It is not evidence for rewriting.
- **Arm D (TF-IDF + logistic regression, no LLM)** scored 13 to 18% stream accuracy, far below the LLM arms. It is a reference only.
- This matches the two pilot rounds on development seeds (`docs/research/PILOTS.md`): simulated pass probability was 0.0 before the run. The freeze was deliberate; the result is a valid, expected "fail", not a failure of the run.

## Arm summary (mean over 5 seeds, percent)

| arm | stream | pre-drift | post-drift | audit post-drift | area | priority | owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | 34.3 | 34.2 | 34.4 | 35.4 | 61.2 | 55.5 | 63.7 |
| B | 39.4 | 39.6 | 39.1 | 38.4 | 67.9 | 55.9 | 70.3 |
| C | 39.6 | 39.6 | 39.5 | 37.3 | 67.8 | 56.1 | 70.1 |
| D | 16.7 | 14.6 | 18.4 | 24.7 | 29.2 | 53.7 | 35.5 |

Per-seed, per-arm tables (labels consumed, recovery, requests, calls, chatter false positives) are in the report: `uv run python -m rsi.experiment.report --experiment-id headline`. Chatter false positives: 0.0 for A, B and C on every seed. Recovery after the drift: arms mostly reached the tolerance in the minimum time (60 tickets); seed 1 was slower (A 64, B 260, C 202).

## Promotions (all changed sentences)

Only one candidate was promoted in 30 attempts (arm C, seed 1, bundle 0002): gate B gain 12.5 points, p = 0.009, on the gate set. It rewrote the editable region (shown in the report). It did not improve the audit. Reading the changed sentences: nothing unusual or injected; it rewords the rules and moves the P2 definition toward "broken or unusable features, intermittent failures, timeouts". 29 attempts were rejected by the gate (including all 24 on seeds 2 to 5).

## Cost and calls

Whole project to date about $3.5 on Bedrock (about 51,000 logged calls (estimate)). The headline run itself is about $1.5 (seeds 1 to 4 were $1.16 when last counted, plus seed 5 and the seed 2 resume).

## Limits (read before quoting this)

- **Simulator only.** Firefox Bugzilla text with a hidden policy and a scripted human with one drift. It says nothing about a real team.
- **One weak classifier.** Nova Lite at temperature 0 gets about 34% joint accuracy; a stronger model might behave differently. The proposer was Mistral Large 3 only.
- **Small audit.** 150 tickets per seed gives about ±4 points of noise; five seeds do not rule out a small effect (the design chose +4 as the smallest effect that counts).
- **Rewriting scope.** Only a ~500-character editable instruction region could change; 6 attempts per seed (capped by label supply, about 12 labels a week and a 2-week gap).
- **The question changed once** after pilot data: arm C became B + rewriting (author's decision, development seeds only). The original C (instruction rewriting alone) never beat the baseline in the pilot.
- **Threshold relaxations after seeing data** in Stage 0 are listed in `docs/research/STAGE0.md`.
- **Injection check** found no injected instruction in 18 candidates on a dev seed; this is not proof of resistance.
- **Not recursive.** The optimizer and gate were fixed; this tests prompt improvement from corrections only.
- Sensitivity runs (different thresholds or models) were **not** done; the verdict above is the single pre-registered test.
