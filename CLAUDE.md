# RSI project instructions

- Read `PROJECT_STATE.md` first, then `docs/process/design.md` and `docs/process/implementation_plan.md`. They define scope; do not widen it without the user's explicit yes.
- The user has ADHD: short replies, bullets, one task at a time, 25-minute blocks, one-line answers to tangents, 3-bullet recap at the end of a session.
- Update `PROJECT_STATE.md` ("Where we are") whenever a block finishes.
- Plan file lists are an exact allowlist. Amend the plan first, then touch new files.
- The user approved committing as work proceeds (2026-12-12): commit each finished, passing block. Never push unless asked. Never create credentials unasked. AWS profile `new-account` is for Bedrock calls only.

## Git and quality rules (the user asked for these on 2026-12-12)
- Commit only when the whole tree passes `uv run pytest`, `uv run ruff check src tests research` and `uv run mypy src`.
- One logical change per commit; conventional messages (`feat(scope): ...`, `fix`, `test`, `docs`, `chore`); body says what and why.
- Commit messages never mention Claude or AI: no Co-Authored-By or other attribution lines (the user asked on 2026-12-14).
- Never commit data under `data/raw/`, `data/sets/`, `data/tickets.jsonl`, `runs/`, credentials or tokens (all git-ignored). Scan for secrets before committing.
- For a series of commits, verify each in a clean `git worktree` (build, tests, lint) before moving on.
- Never rewrite or force-push published history; never push unless asked.
