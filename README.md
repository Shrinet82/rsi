# RSI

A self-hosted ticket system with a triage agent that learns from your team. It runs as one `docker compose up -d` on your own machine.

- **Tickets your team owns.** Create, assign, link (blocks, relates, duplicates, parent), comment and close. My work shows what is yours.
- **An agent suggests area and priority** for every new ticket within seconds, using an LLM shown the most similar tickets your team has already reviewed.
- **People stay in charge.** Suggestions wait on the Review page. Accept one, fix it, or dismiss it. Nothing changes a ticket until a person says so.
- **It improves itself, carefully.** A small learner studies your reviews. It may override the LLM only after a statistical gate shows it is right more often, on reviews it has never seen. Every attempt is listed on the Learning page, including the ones that failed.

## Quick start

```bash
mkdir rsi && cd rsi
curl -fsSL https://raw.githubusercontent.com/Shrinet82/rsi/v0.2.0/deploy/install.sh | sh
# edit .env: RSI_BASE_URL and AWS credentials (or RSI_BRAIN_PROVIDER=fake to try it without model calls)
docker compose up -d
docker compose logs rsi-server | grep "setup link"
```

Open the setup link, create the admin, add a few areas under Settings, and invite your team. The full guide, with HTTPS, backups and upgrades, is in [docs/INSTALL.md](docs/INSTALL.md).

## How the learning works

1. **A new ticket gets a suggestion.** The LLM (Amazon Nova Lite on Bedrock by default) sees the ticket and the most similar reviewed tickets as examples. This part helps from the very first review.
2. **A person reviews it.** Accept, or fix the area or priority. 15% of reviews are blind: the agent's answer is hidden, which measures whether people accept out of habit.
3. **The gate decides when the learner may help.** After a review is 14 days old (people may still change their mind before that), it can be used to test. Once 100 such reviews exist, the gate picks the best trust thresholds on one part of them and tests them on another part. It promotes only a gain of at least 2 points with p < 0.05. Each attempt needs at least as many fresh reviews as all earlier ones, so the tests keep getting stronger.

The design and its reasoning are in [docs/process/product_design.md](docs/process/product_design.md).

## Where it came from

RSI began as a pre-registered study of self-improving triage, run in a simulator on 8,578 real Firefox Bugzilla tickets with real Bedrock models:

| Approach | Result |
| --- | --- |
| LLM + retrieved past reviews | **+4 to +6 points** over a fixed prompt, on every seed |
| LLM rewriting its own prompt (gated) | no gain beyond retrieval (1 promotion in 30 attempts) |
| LLM + retrieval + a learner from reviews (gated), the design RSI ships | **about +3 points** more, once about 700 reviews existed (one seed, confirmed by an offline replay) |

The lesson that shaped the product: **the limit was data, not cleverness.** Self-improvement worked only where it had enough reviewed examples, so RSI is built to collect clean reviews as part of normal work. The details are in [docs/research/](docs/research/).

## Repository

```
server/            Go web app: pages, sign-in, tickets, review rules, job queue (the only database user)
src/rsi/brain/     Python brain: suggestions and the gate, over HTTP (no files of its own)
src/rsi/           the research code and rsi-lite, a single-user command-line version
deploy/            Dockerfiles, compose files, install script
docs/              install guide, design and plans, research results
```

**Development:**
- `make go-test` and `make go-vet` run Go inside the official image.
- `make contract` runs the Go client against a real brain container.
- `uv run pytest`, `uv run ruff check src tests research` and `uv run mypy src` check the Python side.
- `docker compose -f deploy/docker-compose.yml up -d --build` runs everything from source.

## License

MIT. See [LICENSE](LICENSE).
