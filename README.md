# RSI: a self-improving ticket-triage bot

RSI reads messages from a team chat and decides whether each one is a work item. For each work item it picks an area, an owner and a priority. It learns from the corrections your team already makes, and it changes its own behaviour only when a statistical gate shows that the change helps on held-out data.

This is a baseline to build on. It is a working tool backed by a careful study of when self-improvement actually works.

## Why it helps

- **Less triage by hand.** New messages are sorted and routed to an owner as they arrive.
- **It gets better from the corrections you already make.** Each correction becomes a retrieved example for the LLM and training data for a small learner.
- **It cannot silently get worse.** Every self-change is tested on corrections it has never seen and needs a clear, significant gain. Every attempt, passed or rejected, is recorded.
- **It's cheap.** About $0.00008 per message on Amazon Nova Lite.

## How it works

```
message ─► LLM (with your most similar past corrections as examples) ─► is it a ticket? area, priority
                                                                          │
               learner trained on your corrections ─► confident? ─────────┤ overrides a field only above
                                                                          │ its trust threshold
                                                                          ▼
                                                               area, owner, priority
your corrections ─► `rsi improve` ─► the gate: new thresholds must beat the current ones on held-out
                                     corrections (≥ 2 points, paired bootstrap p < 0.05) or nothing changes
```

The LLM always answers first, and it alone decides whether a message is a ticket or needs a human. The learner can override area or priority, but only above a trust threshold that the gate has approved. That threshold starts at "never", so on day one the bot is the plain LLM with examples. Trust in the learner has to be earned.

## Quick start

Requirements: Python 3.10, [uv](https://docs.astral.sh/uv/), and AWS credentials with Bedrock access to `us.amazon.nova-lite-v1:0`.

```bash
git clone https://github.com/Shrinet82/rsi.git && cd rsi
uv sync
uv run rsi init                                   # creates ./rsi-workspace
```

Edit `rsi-workspace/team.yaml` (your areas, owners and priorities) and `rsi-workspace/config.yaml` (AWS profile and regions). Then:

```bash
echo "Checkout fails with a 500 error when paying by card" | uv run rsi triage
uv run rsi triage --jsonl tickets.jsonl           # {"id": "...", "text": "..."} per line
uv run rsi correct <ticket_id> billing P1         # the right answer; confirming a right answer counts too
uv run rsi improve                                # runs the gate; needs 60+ corrections
uv run rsi status
```

To try it without AWS, set `provider: fake` in `config.yaml` for a dry run with no model calls.

## What we found

The design comes from a pre-registered study in a simulator. The simulator replays 8,578 real Firefox Bugzilla tickets, adds a hidden routing policy that changes midway, and uses a scripted team that corrects the bot. It ran on real Bedrock models. Full write-ups are in [`docs/research/`](docs/research/).

| Approach | Result |
| --- | --- |
| LLM with a fixed prompt | baseline |
| **LLM + retrieved past corrections** | **+4 to +6 points** over the fixed prompt, on every seed |
| LLM rewrites its own prompt from corrections (gated) | **no gain** beyond retrieval: 1 promotion in 30 attempts, 5 seeds |
| Evolving the retrieval settings (gated) | a plateau: 0 of 6 changes passed (1 seed) |
| **LLM + retrieval + learner from corrections (gated)**, this tool | **about +3 points** over LLM + retrieval after the policy change (1 seed, 4,770 tickets; an offline replay agrees) |

- **The limit was data, not cleverness.** Rewriting its own prompt didn't help the bot, while more corrections did. A text model needs about 1,000 corrections to beat the LLM on priority.
- **The gate earns its keep.** It rejected dozens of changes that looked better on small samples but didn't hold up on held-out data, and it never promoted a harmful one.
- **The total research cost** was about $7 in model calls.

## Where this sits on the road to RSI

RSI usually means recursive self-improvement: a system that improves itself, including how it improves. This tool is a step on that road, not the whole thing.

- **It is** a closed, gated self-improvement loop. It collects feedback, proposes a change to itself, tests it on held-out data, and promotes or rejects it with an audit trail.
- **It isn't yet** recursive. The gate and the improver are fixed, and only the learner's trust thresholds change.

Natural next steps are on the roadmap: let the improver propose new features and learners (not just thresholds), learn when to ask a human, and run the loop continuously from a chat integration.

## Limits

- The research numbers come from a simulator with scripted corrections, not from live teams.
- Corrections are biased toward the bot's mistakes. Confirming correct answers with `rsi correct` keeps the gate's data balanced.
- The LLM is called for every message, so cost doesn't fall as the learner improves.
- Only Amazon Bedrock is supported for now. Providers sit behind one small interface (`src/rsi/interfaces.py`).

## Repository layout

```
src/rsi/app.py, cli.py        the product (workspace, triage, correct, improve, status)
src/rsi/arms/                 classifiers: LLM + retrieval (few_shot), hybrid learner (hybrid), research arms
src/rsi/promoter/, experiment/ gate, statistics, verdicts
src/rsi/sim/                  the simulator used for the research
tests/                        331 tests (product tests in tests/product)
docs/research/                results, pilots, findings
docs/process/                 design, implementation plan, design reviews
research/                     dataset builder and early probes
```

Development checks: `uv run pytest`, `uv run ruff check src tests research`, `uv run mypy src`.

To reproduce the research, see `docs/research/RESULTS.md`. You need the dataset, rebuilt with `research/scripts/build_dataset.py` from the public Bugzilla API (`research/spikes/bugzilla_fetch.py`).

## License

MIT. See [LICENSE](LICENSE).
