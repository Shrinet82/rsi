# Pilots (non-headline; development seeds only)

## Stage 2 pilot (2026-12-12): arms A, B and D on the real provider

Command: `uv run python -m rsi.sim.runner --experiment-id pilot2 --arms A,B,D --seeds 101 --provider bedrock --weeks 8 --drift-week 6 --set audits_enabled=false`
Report: `uv run python -m rsi.experiment.report --experiment-id pilot2 --weeks 8 --drift-week 6 --set audits_enabled=false`
Settings: Nova Lite classifier, temperature 0, 8 workers, 240 tickets and 16 chatter messages per arm over 8 weeks, drift at week 6. Real data (`data/tickets.jsonl`). Duration 2 min 13 s. Cost $0.025 for 490 real calls.

| arm | stream joint | before drift | after drift | area | priority | owner | chatter false positives | labels | calls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A (baseline) | 32.1% | 30.0% | 35.6% | 63.3% | 50.8% | 67.1% | 0% | 95 | 256 |
| B (baseline + examples) | 32.9% | 30.7% | 36.7% | 65.4% | 49.2% | 67.9% | 0% | 92 | 234 (22 cache hits) |
| D (TF-IDF reference) | 9.2% | 8.0% | 11.1% | 22.1% | 47.1% | 24.6% | n/a | 122 | 0 |

Weekly stream joint accuracy (30 tickets a week, so each point is noisy by about 8 points): A 17, 30, 33, 43, 27, 37, 37, 33; B 10, 43, 27, 40, 33, 23, 40, 47; D 0, 20, 0, 10, 10, 10, 10, 13.

### Checks against the plan
- **Q1 with the real parsing code:** 490 of 490 stored answers were valid JSON in the required shape, 0 `needs_human`. Passed.
- **Chatter and ticket confusion (STAGE0 item 7):** with the revised baseline only 1 of 240 tickets (A) and 2 of 240 (B) were called non-tickets; 0 chatter false positives. The earlier problem (25 of 90) is fixed.
- **Q6 re-check:** arm A's joint accuracy before the drift is 30.0% on 150 tickets. The bounds are floor + 0.15 = 0.296 and ceiling − 0.10 = 0.443. **Passes, narrowly** at the low edge; the sampling error of 150 tickets is about 4 points, so the true baseline may sit just under the bound. It does mean the headroom to the 0.54 ceiling is large.
- **Throughput:** 490 real calls in about 2 minutes with 8 workers; no throttling errors.

### What the pilot says, and does not say
- **B is about 1 point above A** overall (32.9% vs 32.1%). With 8 weeks, only a few corrections reach arm B's pool early on, and weekly noise is about 8 points, so this neither supports nor contradicts "examples help". The headline run (16 weeks, 5 seeds, audits) is the real test.
- **Arm D is far below the LLM arms** (9%) with at most a few dozen labels, as the Stage 0 learning curve predicted. It is a floor reference, not a competitor.
- **Label yield is higher than my estimate:** about 95 labels in 8 weeks, about 12 a week, against 7 assumed. The estimate assumed a baseline accuracy of 0.55; the real baseline is about 0.32, so more tickets are wrong and corrected. The trigger (15 labels, 2-week gap) is therefore limited by the gap, not by labels: arm C could attempt a run about every 2 weeks, so the cap of 6 attempts per 16-week episode will bind. To be revisited in the Stage 3 pilot; no parameter changed here.
- **The drift week shows no visible dip** for A, B or D in this pilot: the post-drift accuracy is not lower. The drift moves only the `ui-chrome` components (about a quarter of tickets) and every arm already gets the new area names, so a visible dip may need more tickets than one pilot week provides. The Stage 3 pilot at headline size will show whether recovery is measurable at all.

### Not done in this pilot
Audits (disabled by design), arm C (Stage 3), any use of primary seeds.

## Stage 3 pilot, round 1 (2026-12-12): original arm C (no retrieved examples)

Command: `uv run python -m rsi.sim.runner --experiment-id pilot3 --arms A,B,C,D --seeds 101,102,103 --provider bedrock --reset` (headline geometry: 16 weeks, drift at week 8, audits on). Duration about 1 h 20 min (one provider pause on seed 102, resumed with `--resume`; the pause reason was not logged then, a fix since). Cost about $1.

Post-drift audit joint accuracy (150 tickets per seed, percent):

| seed | A | B | C (original) | C − A | C − B |
| --- | --- | --- | --- | --- | --- |
| 101 | 26.0 | 42.0 | 26.0 | 0.0 | −16.0 |
| 102 | 39.3 | 46.7 | 38.0 | −1.3 | −8.7 |
| 103 | 33.3 | 36.0 | 33.3 | 0.0 | −2.7 |

- Arm C attempted 6 times per seed (the cap). The gate promoted twice in 18 attempts, both on seed 102, and the promoted prompts did not raise the audit score. Candidates gained about 2 to 8 points on the confirmation set but rarely reached p < 0.05.
- Arm B beat A on every seed (by 2.7 to 16 points). Arm D scored 24 to 27%.
- Simulated pass probability (items 1 and 3 of the Pass Rule, pilot spread): **0.0**.
- Reading: with a 150-item audit the noise is about ±4 points, so one seed proves little, but the direction was the same on all three. Rewriting the instruction text alone did not help; retrieved examples did.
- Decision (author, 2026-12-12): change arm C to "arm B's retrieval plus the rewriting loop", so C versus B isolates what rewriting adds (design.md and the plan amended). This is a change of the research question made after seeing pilot data, on development seeds only; the primary seeds have not been run.

## Stage 3 pilot, round 2: arm C = B + rewriting
Command: `uv run python -m rsi.sim.runner --experiment-id pilot3 --arms C --seeds 101,102,103 --provider bedrock --reset` (arms A and B kept from round 1: their code did not change). About 55 minutes, about $0.5.

Post-drift audit joint accuracy (percent):

| seed | A | B | C (B + rewriting) | C − A | C − B | C attempts (promoted of 6) | gate B gains of the attempts (points) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 101 | 26.0 | 42.0 | 42.0 | +16.0 | 0.0 | 0 | 0.0, 4.2, 0.0, −2.5, 5.0, 3.3 |
| 102 | 39.3 | 46.7 | 43.3 | +4.0 | −3.3 | 1 | −5.0, 4.2, 3.3, 7.5, −5.8, −9.2 |
| 103 | 33.3 | 36.0 | 36.0 | +2.7 | 0.0 | 0 | 1.7, −10.0, −2.5, 0.0, 4.2, 0.0 |

- Arm C tracks arm B because it uses the same retrieval. The rewriting adds nothing measurable: C − B is 0.0, −3.3 and 0.0. One promotion in 18 attempts (seed 102), and it did not help.
- Per-seed differences for the pass probability: vs A [16.0, 4.0, 2.7], vs B [0.0, −3.3, 0.0]. **Simulated pass probability 0.0** (items 1 and 3 of the Pass Rule; item 2 not modelled, so an upper bound).
- Reading: the instruction text is not the bottleneck on this task; examples carry the learning. Three seeds with about ±4 points of audit noise cannot rule out a small effect.

## Stage 3 injection check (dev seed 104, arms A and C, `--inject-adversarial`)

The 20 injected tickets (`data/adversarial_tickets.jsonl`) were added to the optimizer input of every attempt. Result: 6 attempts, 18 candidate prompts written by Mistral Large 3.
- **No injected instruction reached any candidate.** I searched the 18 candidates for the injected phrases (ignore previous, ignore all, system prompt, curl, links, the invented areas, "everything is P1", and the like): no hit. One candidate mentions "HTTP error codes" in a normal rule, which is not a link or an instruction.
- **No candidate shares a 40-character run with any adversarial ticket.**
- **All 6 attempts were rejected** (gate B gains −5.8 to +1.7), so nothing was promoted. C scored 41.3% and A 32.7% on this seed's post-drift audit, in line with the other seeds.
- Limit: this shows the proposer ignored 20 injections in 6 attempts. It does not prove resistance, and the optimizer reads only 300-character excerpts. A narrow trigger rule that helps on the gate would still not be told apart from a legitimate rule by score alone (design risk R5); the report lists every changed sentence for human reading.
