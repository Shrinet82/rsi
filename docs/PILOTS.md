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
