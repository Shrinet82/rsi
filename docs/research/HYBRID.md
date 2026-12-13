# Exploratory arms after the headline: E (evolving retrieval) and H (hybrid learner)

These runs came after the pre-registered headline (`RESULTS.md`, arm C vs A and B). They are exploratory, on one seed each. They show where the gain comes from. They are not confirmatory tests.

## Arm E: evolve the retrieval settings (2026-12-13)

- **What changes:** arm B's retrieval settings (number of examples, example length, minimum similarity, recency half-life, maximum per area, order). Mistral Large 3 proposes new settings from summary statistics and never sees ticket text.
- **The gate:** a 300-ticket rank set, then a 1,000-ticket judge set; a change needs at least +2 points and p < 0.05.
- **Seed 1:** 6 attempts, all rejected (judge gains +1.2, −1.0, +0.4, +0.5, −1.5, −2.7 points). The settings never changed, so E behaved as B: post-drift audit E 38.0% vs B 38.7%.
- **Cost:** about 19,200 calls, $1.48. Seeds 2 to 5 were not run.
- **Reading:** retrieval sits on a plateau, and tuning it gives no measurable gain.

## Diagnostic: what limits the bot (no model calls)

- **Where B goes wrong:** on the post-drift audit, B gets area right 65.7% of the time, priority 56.2% and both 37.7%. The biggest single error is true P2 answered as P3 (428 of 735 P2 items).
- **A text model can learn priority.** Five-fold TF-IDF + logistic regression gets priority right 71.3% of the time, area 78.5% and both 57.0%.
- **Its learning curve (both right, held-out):** 100 labels 18%, 500 labels 38% (equal to the LLM arms), 1,000 labels 46%, 4,000 labels 56%.
- **The headline episodes produced only about 170 labels each,** so label volume, not the improver, was the bottleneck.

## Arm H: LLM + retrieval + a learner from corrections (2026-12-13)

- **Design:** the LLM (arm B) always answers. A TF-IDF + logistic-regression learner, refit on all current corrections, replaces area or priority when its probability reaches that field's threshold. The loop tunes the two thresholds with an exact grid search on a rank set and needs at least +2 points and p < 0.05 on a judge set. Thresholds start at "never trust".
- **Pilot:** development seed 101, a 45-week stream of about 4,770 tickets, with the policy change at week 23. It made 21,565 calls, cost $1.61 and took about 70 minutes.

| | B | D (learner only) | H |
| --- | --- | --- | --- |
| Stream, all | 42.5% | 34.8% | **44.4%** |
| Stream, after the policy change | 44.3% | n/a | **47.4%** |
| Last 500 tickets | 41.4% | 40.1% | **46.3%** |
| Audit before the change (150) | 54.7% | 50.0% | **59.3%** |
| Audit after the change (150) | 49.3% | 50.0% | **53.3%** |

- **Promotions:** one, at 709 corrections, with thresholds of 0.65 for area and 0.65 for priority (judge +3.1 points, p = 0.002). The other 11 attempts were rejected: rank-set gains of 2 to 5 points did not hold on the judge set.
- **How much the learner decided:** it overrode priority on 21% of tickets and area on 1%.

### Offline replay (no model calls)

The replay reused B's stored LLM answers and H's corrections, on the 2,438 post-drift stream tickets, with the learner refit weekly.

| Learner variant | Gain over B after the change |
| --- | --- |
| **As built (all current corrections)** | **+2.9 points** (the real run: +3.1) |
| Only post-change corrections | +0.9 |
| Recency weighting (8-week half-life) | +0.7 |
| Pre-change corrections weighted 0.2 | +1.0 |

- **More corrections beat fresher ones:** dropping old corrections hurt.
- **The area learner is weak after the change** (44.8% vs the LLM's 72.2%), because new areas have few examples. The gain comes from priority.
- **The +4.0 on the 150-item audit was partly luck.** The larger stream puts the gain at about +3 points.

## Conclusion

Self-improvement worked here only where it had data to stand on. Rewriting the prompt (C) and tuning retrieval (E) gained nothing measurable. A gated learner from accumulated corrections (H) gained about 3 points once it had about 700 corrections. That's one seed, so it is suggestive, not confirmed. H is the design behind the `rsi` tool.
