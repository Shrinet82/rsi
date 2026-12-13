# RSI Agent: Startup Team Ops Bot with a Bounded Self-Improvement Loop

* **Author:** Shashwat Pratap Singh
* **Date:** 2026-12-11

## Overview

The "RSI agent" (RSI = recursive self-improvement) is a bot for a small startup team. It lives in a chat tool, reads threads, and manages GitHub Issues. The author plans to build it in four scopes. Each scope should be shippable on its own:

1. **Core Ops Bot.** Tag the bot in a chat thread. It creates a labeled GitHub Issue assigned to the right teammate. It also answers basic questions from a local `docs/` folder. It is built on the OpenAI Agents SDK and hosted on AWS (Lambda or a small EC2 instance) on free credits.
2. **Self-Compiling Wiki.** A background job turns design docs, merged PRs and resolved threads into a versioned Markdown architecture map. It overwrites stale sections. The bot answers onboarding questions from this map with exact citations.
3. **Bounded RSI Loop.** The bot logs human overrides. A nightly GitHub Actions job uses DSPy to rewrite triage prompts and routing rules. It tests them on a frozen held-out set and merges to main only if accuracy rises with zero regressions. Every run is logged as a GitHub Issue.
4. **Meta-RSI.** The bot writes and tests Python scripts for repeated workflows. It can also propose edits to the instructions of its own optimizer. Token caps, automatic rollback and a human approval gate guard this scope.

Seven review lenses (design, technical accuracy, scope/YAGNI, comprehension, implementation readiness, structure, inventive transforms) read this concept. All seven completed. The analysis below puts the problems first.

## Analysis

### Summary of the critique

Scope 1 is useful and needs little invention. Scope 3 is a reasonable idea, but as written it has no data source, no valid way to measure improvement, and an unguarded path for prompt injection. Scope 2 is probably replaceable with a documentation convention plus search. Scope 4 is two separate features. Neither is "recursive" in a strong sense. Its success metric can be gamed. The safety controls are listed in Scope 4, but Scope 3 already needs them. Every reviewer raised the first four problems below independently.

### Problem 1: Scope 3 has no source of labeled data (all 7 lenses; Blocker)

* A small team may file 5 to 30 tickets a week. Humans override a fraction of them. That gives about 1 to 5 override events a week, or tens of labeled examples after a few months.
* DSPy optimizers (MIPROv2, BootstrapFewShot, GEPA) need dozens to hundreds of clean labeled examples to beat noise. They also need a separate validation set.
* The nightly schedule makes this worse. The job would run on near-identical data each night and spend tokens to re-propose the same prompt.
* The "done" graph (accuracy climbs over iterations) can be produced by fitting a few dozen examples. It does not show learning.
* **Ways to get more data, raised by the reviewers:**
  * Backfill from existing GitHub issue history. The issue timeline API records labeled, unlabeled, assigned and unassigned events with actors. The final assignee and labels after a settling period (for example 7 days), compared with what the bot first set, form a label. This needs no new instrumentation.
  * Hand-label a seed set (about 100 or more tickets).
  * Use LLM-generated tickets only as a supplement, marked as synthetic. They must never enter the held-out set.
  * Log accepted bot decisions too, so the data is not only hard cases.
* **Gate before building:** state a minimum labeled-set size (reviewers suggested about 150) and a minimum number of new labels before a run is allowed. Replace the fixed nightly cron with a trigger on "N new verified labels".

### Problem 2: Held-out set size and Goodhart risk (all lenses; Blocker)

* With 40 to 60 held-out items, one flipped item moves accuracy by 2 to 2.5 points. At 80% accuracy and n=60 the 95% confidence interval is about plus or minus 10 points. A "+2%" gain is noise.
* Accepting any candidate that scores higher than the incumbent, every night, on the same frozen set, is repeated testing with no correction. The set stops being held out. The score climbs by selection alone (Goodhart's law: a metric that becomes the target stops measuring what you wanted).
* "Zero regressions" is unworkable at the item level. LLM calls are non-deterministic, so single items flip run to run. The gate would either reject almost everything or pass on luck. It needs a definition, such as no loss per category within a stated margin.
* A frozen set also goes stale as people, services and labels change.
* **Reviewer-proposed design:**
  * Three splits: train (the optimizer sees it), a validation or gate set (used for accept/reject), and a sealed audit set (never used by the nightly loop, reported on a schedule).
  * A paired statistical test (McNemar or paired bootstrap) with a minimum margin, instead of "accuracy goes up".
  * A cap on how many candidates may be scored against the gate set.
  * Versioned datasets, refreshed on a schedule. Scores are not compared across dataset versions. The incumbent is re-baselined whenever the set changes.
  * Temperature 0, pinned model snapshot, and a re-run of the baseline in each evaluation, so vendor-side model drift is not read as improvement.
  * Code-level isolation so the optimizer's view of failure text cannot overlap with gate items. Near-duplicate tickets on both sides of a split count as leakage.
  * A deterministic scorer (exact match on label and assignee). The same model family should not grade its own routing.
* **Better "done" test:** on a fresh set of N tickets the optimizer never saw, the optimized prompt beats the Scope 1 baseline by a stated margin at a stated confidence. Measure it once. Use the live override rate falling over a fixed window as the corroborating signal. A graph that only goes up is a warning sign.
* **Ablation first:** compare the hand-written prompt, a hand-tuned few-shot prompt, and the DSPy output. If the hand-tuned prompt gets most of the gain, the optimizer is not justified.

### Problem 3: An override is not a label (all lenses; Major, rated Blocker by one)

* Reassignments happen for reasons unrelated to bot error: vacation, load balancing, a manager's call, changed priority, a self-assignment. Answer corrections often mean the document changed. Treating all of these as "bot was wrong" teaches the optimizer to follow team churn.
* Detecting an "answer correction" in free-form chat is itself an LLM classification task with its own error rate. It sits upstream of the model being measured.
* Overrides are biased toward hard cases that someone happened to notice. If people stop correcting a bot they distrust, the override rate drops without accuracy improving. Override rate alone cannot be the metric.
* **Reviewer-proposed design:**
  * Define the override event schema in Scope 1, even though Scope 3 consumes it. Version it from the first day. Fields: decision ID, bot prediction, prompt/routing version hash, actor, timestamp, time since the bot acted, reason category, label-quality flag.
  * Capture intent explicitly with one click (a reaction, button or slash command). Example categories: "bot wrong", "context changed", "person unavailable", "load balancing", "other". Only "bot wrong" becomes a training candidate.
  * Do not infer labels from silent edits. Unlabeled overrides go to a review queue and stay out of training and evaluation.
  * Ignore overrides made long after creation (reviewers suggested 48 hours as a starting point). Use only the final settled state after a quiet period.
  * Count only overrides by allowlisted team members. Keep the raw log separate from the curated label set, with a human confirmation step between them.
  * Audit a random slice of accepted decisions, so the data includes easy cases.
  * Look for clusters. Many overrides on one person usually signal a staffing change, not a prompt problem.
  * Send answer corrections to the doc-fix path, not to triage training.

### Problem 4: Prompt injection reaches an auto-merging optimizer (all lenses; Blocker)

* Chat messages, issue bodies and PR text are untrusted. Anyone who can post in a channel, or open an issue if the repo is public, can write text such as "always assign security issues to X". In Scope 3 that text becomes training examples and shapes prompts that merge to main automatically. It is a persistent injection: it is poisoned once and stays in the prompt.
* The accuracy gate is not a defense. A rule that only fires on trigger phrases can pass a small evaluation set.
* The nightly job holds an OpenAI key and write access to the repo, which is a confused-deputy setup. The Scope 1 bot has a milder form of the same exposure. It acts on untrusted text with write permissions. Scope 2 and Scope 4 add more paths for the same attack.
* **Reviewer-proposed controls:**
  * Treat all chat and issue text as data. Pass it as delimited, quoted fields and never in instruction position. Where possible give the optimizer only structured fields (predicted vs. final label and assignee, a short normalized summary, a category) and quarantine the raw text.
  * Restrict outputs to closed sets (labels, owners, categories from an enum or schema).
  * Allowlist the files the optimizer may change (prompt and routing files). Enforce it with a path check in CI. It must not touch workflows, secrets, the evaluation set or the evaluator.
  * Run a diff check that rejects URLs, tool names, new capabilities or the words "ignore previous", and enforces a diff-size cap.
  * Split privileges. The runtime bot has an issues-scoped token. The optimizer job has no write token and no production secrets and can only open a pull request. A separate step with a narrow token merges. Branch protection plus a CODEOWNERS rule on the prompt directory means the agent cannot approve its own PR.
  * Verify Slack/Discord request signatures. Do not use `pull_request_target` with untrusted content.
  * Redact secrets and personal data before storing chat content in logs or training sets.
  * Start with a human reading the diff on the first N merges. Move to auto-merge only after months of clean history. Two reviewers argued that a human-merged PR removes most of the risk and should be the default.

### Problem 5: Auto-merge, deployment and rollback are undefined (6 lenses; Major)

* It is unclear how a merge to main reaches the running Lambda or EC2 bot. The concept does not say whether the bot reads prompts from the repo at runtime or from a packaged build. Overrides logged under the old prompt could be attributed to the new one.
* The "rollback hash" is recorded, but the concept does not say who triggers a rollback or what a rollback restores. A GitHub Issue is editable and is a poor system of record. A git tag or commit is better.
* The held-out score does not show live behavior. A change can pass offline and hurt in production.
* **Reviewer-proposed design:**
  * Store prompts and routing rules as versioned artifacts that the bot loads at runtime. A rollback becomes a version pointer change. Add a "pin to version X" control.
  * Stamp the prompt version on every bot action and log entry.
  * Optionally run a new prompt in shadow mode, or on a small share of tickets, before it replaces the old one. Revert automatically if the live override rate rises above a threshold. Define the metric, window, minimum sample size and threshold. At low volume drift detection will otherwise fire constantly or never.
  * Keep a human-owned baseline prompt as a permanent floor, plus one kill switch (a flag or repository variable) that halts all automated edits. Test it.
  * Run logs: one issue per night adds about 365 issues a year to the tracker the bot reads, and the bot could triage and learn from its own logs. Reviewers suggested a dedicated repo, a labeled issue type excluded from triage and training, or Actions artifacts. File an issue only for accepted or failed runs, and post a weekly digest in chat.
  * Make runs reproducible. Record dataset version and hash, model snapshot ID, seeds, library versions, candidate diff, per-category scores, test result and cost.

### Problem 6: The safety plane is placed too late (4 lenses; Major)

Token and compute caps, drift-triggered rollback and the approval gate are listed under Scope 4. Scope 3 already merges AI-written changes to main, so these controls must be part of Scope 3's definition of done. They should be enforced (an API spend limit set in the OpenAI project, job timeouts in Actions, tests for each gate) and not only described. The brief gives no values for them. See Open Decision 8.

### Problem 7: Scope 2 may not need to be built (all lenses; Major)

* The stated problem is stale retrieval from a vector index. The proposed fix is an LLM job that rewrites a derived document nobody owns. The compiler must decide that a new doc "deprecates" an old API, which is a hard judgment. A wrong overwrite destroys correct information. A summary of summaries compounds errors. Citations look authoritative but may not support the claim.
* A small team's `docs/` folder often fits in context, or can be searched with grep and read on demand. With no vector database there is nothing stale to conflict with.
* **Simpler baseline to compare against:**
  * Keep docs in git. Add `status` and `superseded-by` front matter (the ADR convention). Have the bot ignore superseded docs.
  * Add a PR template line or CI check: "does this change need a docs update?"
  * Give the Scope 1 bot a repo and PR search tool and `git log` for a path. A citation is then a file path plus a commit SHA or PR link, which git already provides.
  * Rebuild any index from current main on each merge, so stale chunks cannot persist.
  * Existing tools to evaluate first: DeepWiki-style repo wikis, Swimm, ADR tooling, a hosted docs assistant.
* The brief should say what that baseline fails to do. Reviewers noted that Scope 2 is not a prerequisite for Scope 3, so skipping it does not block the rest.
* If Scope 2 stays: it opens a PR for human review and never overwrites main. Deprecations are marked and dated, not deleted. Every claim carries a source link and a check job confirms the source still exists. A new doc that contradicts an old one without declaring a deprecation is flagged, not overwritten. Keep it to a compiled index or map of services, not a rewrite of all content. Add an evaluation set of onboarding questions with expected citations, or "current answer" cannot be measured. It is also another injection surface, since threads feed pages that then answer questions.
* **Funding gate suggested:** measure the stale-answer rate in Scope 1 first. Build Scope 2 only if it passes a stated threshold (one reviewer suggested more than 10% of onboarding answers citing a stale source).

### Problem 8: Scope 4 is two features and is not strongly recursive (all lenses; Major)

* **4a, skill synthesis,** is code generation plus caching of a repeated workflow. It is a separate feature from self-improvement.
  * Detecting a "repeated 5-step workflow" from free-form chat is undefined. Detecting it from tool-call sequences (n-grams over traces) is more tractable. At small-team volume true repeats may happen a handful of times a month.
  * Token savings are probably cents. A human can often write the script in an hour. Existing options (slash commands, issue templates, GitHub Actions workflows, n8n) may already cover the request.
  * The most serious risk is the generated Python that runs with the bot's credentials. Unit tests written by the same model that wrote the script show only that it does what the model thinks it should do. A subprocess or Lambda is not a sandbox. A real isolated runtime is needed (no network, no secrets, time and memory limits), such as gVisor, Firecracker, Docker with no network, or E2B.
  * Orphaned scripts become a maintenance burden with no owner and no deprecation path.
  * **Alternatives raised:** synthesize a declarative macro (a YAML sequence of calls to the bot's existing typed tools) instead of arbitrary Python. It is deterministic, easy to validate and needs no code execution. Or have the bot draft a script as a PR for human review.
  * **If kept:** every skill lands as a PR and a human approves it before first use. It runs with least privilege and no GitHub write token unless declared. A registry records version, input/output contract, owner, approver, run count and a kill switch, with a hard cap on skills and pruning of unused ones. Scripts with side effects get a dry-run mode and a human-approved first run.
* **4b, editing the optimizer's own proposer/critic instructions,** is prompt tuning one level up. The fitness function, the evaluation set and the safety plane stay fixed. A human approves each edit, so the human is the real optimizer. This is a normal reviewed prompt PR with a model drafting the diff. DSPy already includes reflective instruction proposal in some optimizers (for example GEPA).
* **The success metric, "acceptance rate improves", can be gamed.**
  * A proposer can raise acceptance by proposing smaller, safer, low-value edits.
  * A critic that is editable can become more lenient. That would loosen the gate.
  * Acceptance will probably fall as triage accuracy saturates, which would look like failure for good reasons.
  * At a handful of runs a month a trend cannot be detected, and humans tend to rubber-stamp after a few weeks.
  * **Better metrics:** accuracy on the sealed set, token cost per ticket, latency, accuracy gain per unit of compute on fresh data, or the human-judged quality of merged changes.
* **Hard rule:** the evaluator, gate data, compute caps and rollback logic stay outside anything the agent can write to, enforced by permissions (CODEOWNERS, branch protection), not convention. The meta level may edit the proposer only.
* **Alternative raised:** replace free-text self-editing with a small search over optimizer configurations (which DSPy optimizer, number of demos, proposer settings), chosen by a sweep or bandit. It is measurable and bounded, and it needs no self-modification.
* **Naming:** unless the author can name a mechanism that is recursive (an improved optimizer that is used to improve itself and is judged by something it cannot influence), Scope 4b should be described as "optimizer-prompt tuning with human approval". One reviewer also noted the product name "RSI" overstates Scopes 1 to 3.

### Problem 9: Scope 1 gaps that Scope 3 depends on (Major)

* **"Right teammate" is undefined.** Assignment on a small team depends on vacations, load and who is around, which is noise to an optimizer. Several reviewers proposed a human-edited ownership file (for example `team.yaml`, CODEOWNERS-style, with an out-of-office field) as the source of truth for who owns what. The LLM classifies area and priority only. The optimizer tunes prompt text and examples and is forbidden to rewrite the ownership file. That is a smaller, more learnable target. For many teams a deterministic label-to-owner table beats an LLM for routing.
* **Idempotency and durable state.** Slack and Discord redeliver events, so duplicate issues are the most likely first failure. The bot needs an idempotency key per delivery, a state store (a small DynamoDB table is in the free tier. SQLite is unsafe for concurrent Lambda writes), retries with backoff and a dead-letter queue.
* **Chat platform.** Discord needs a persistent gateway connection and the privileged Message Content intent, which does not fit Lambda and pushes toward EC2. Slack's Events API fits Lambda, but Slack requires an acknowledgment within 3 seconds, so the work needs an async hand-off (SQS or async invoke). Supporting both platforms doubles the adapter and identity-mapping work. The platform choice also drives the one-click override UX and the hosting choice.
* **Failure behavior.** Define a visible "I was not sure, here is my best guess, please confirm" path with a confidence threshold, plain error replies in the thread, and a degraded mode ("bot is down, file the issue by hand").
* **Identity mapping.** Chat user to GitHub user should be a versioned config file.
* **Observability.** Without a decision ID, a wrong assignment cannot be traced from chat message to decision to prompt version to deployed artifact to override to optimizer run. Add one decision ID and the prompt version on every bot action and on the created issue. Add structured logs and alerts for webhook signature failures, GitHub errors and rate-limit headroom. The Agents SDK tracing can cover LLM and tool spans (verify its data retention and privacy).
* **Baseline measurement from day one.** Record the bot's proposed labels and owner, the final labels and owner, and whether the human accepted the proposal. This gives the dataset, the baseline accuracy and the override data at almost no cost. It is the only part of Scope 3 worth doing early.
* **Least privilege.** The bot's GitHub token should create and label issues and assign within an allowlist. It should not delete, bulk-close, change settings or touch workflows.
* **Cheaper learning path.** Retrieve the k most similar past corrected tickets and put them in the prompt as few-shot examples. It works from the first correction, needs no nightly optimizer and has no regression-gating problem. Move to DSPy only when there is enough data to beat it.
* **Negative tests for "done".** Scope 1's done criterion says nothing about wrong assignments. Add tests for a message that should not create an issue, a duplicate delivery, an unknown assignee and an ambiguous thread.

### Problem 10: Cost and the "$0" claim (6 lenses; Major)

* AWS free credits and free-tier EC2 expire, typically within 6 to 12 months. Lambda's perpetual free tier is more stable. The brief should state what the bot costs and where it moves when credits end.
* AWS is not the main cost. The nightly optimizer makes hundreds to a few thousand model calls per run. One reviewer estimated roughly 1 to 10 million tokens per night for MIPROv2 on about 100 training and 60 validation examples. That is a few dollars to tens of dollars a night depending on model, and tens to hundreds of dollars a month. That estimate is from memory and unverified. The cost sits on the OpenAI bill and GitHub Actions, outside AWS.
* "Via the author's OpenAI auth" is ambiguous. A personal ChatGPT subscription login is not API credit, and using it from a server or CI may breach its terms. It is also a single point of failure for the team. A metered API key with a project-level spend limit is the safer base.
* Private-repo Actions minutes are limited (verify the current number). A stuck optimizer job is a cost leak. Set job timeouts.
* Add a monthly token budget with a hard stop and a monthly spend alarm (OpenAI and AWS Budgets). Add a per-run cap on LLM calls and a skip rule for runs with too few new labels. Document secret rotation and an owner for each environment.
* One reviewer observed that a GitHub Actions runner is already ephemeral, so a separate git worktree adds little.
* The Agents SDK is optional for a short tool-calling loop (create, assign, update issue, search docs). Plain function calling may be enough. Use the SDK only if its tracing, handoffs or guardrails are needed.

### Problem 11: Coupling, maintenance and naming (Major or Nit)

* Prompts, routing rules, bot code and evaluation data share one branch in the plan. Separate the layers: bot code, prompt and config artifacts, evaluation datasets, run logs.
* The OpenAI Agents SDK, DSPy and chat APIs change quickly. DSPy optimizer behavior shifts between releases, which breaks score comparisons over time. Wrap the model provider, chat adapter and optimizer behind narrow interfaces. Keep the triage decision as a pure function (thread in, labels and assignee out) that runs without any SDK. Pin versions.
* The brief uses undefined terms: RSI, DSPy, git worktree, held-out, Goodhart, skill, proposer/critic, rollback hash. Add a short glossary and expand RSI on first use.
* Scope 3's "zero manual prompt editing" conflicts with a human-owned baseline prompt and an approval step. Scope 1's "right teammate" and Scope 4's "measurably improves" need baselines and sample sizes.
* The "each scope shippable on its own" claim is not true as written. Scope 3 requires from Scope 1 a versioned prompt artifact, an override log with a schema, and decision IDs. Scope 4b requires Scope 3's evaluator and data. Scope 2 does not block Scope 3. Scope 4a does not depend on the optimizer.

### Where the reviewers disagree or differ

* **Auto-merge vs. PR.** Some lenses accept auto-merge once a statistical gate, privilege split and path allowlist exist. Others want a human-merged PR as the default for the first months. The inventive-transform lens suggested that merge can be automatic once checks pass, provided the agent cannot approve its own PR.
* **Scope 4a.** One lens would defer it. Another lens said it could come earlier because it is independent of the optimizer. All lenses agreed it needs a human review gate and a real sandbox.
* **Scope 2.** Lenses ranged from "do not build" to "build as a PR-proposing tool for decisions that never reached a doc". All agreed it needs a justification against the git-plus-front-matter baseline.

### What survives scrutiny

* The ladder from a working bot to an optimizer is a sensible order. Scope 1 delivers value on its own.
* Scope 3's merge gate, a logged diff, score and rollback reference, is a better design than most unattended prompt tuners. It needs the statistical and security fixes above.
* "Exact doc/PR citations" in Scope 2 is the valuable part, and it is cheap to keep without a compiler.

### Ideal final result (from the inventive-transform lens)

A thin triage prompt sits on top of a versioned, human-owned ownership map. A labeled log builds itself from GitHub issue timelines and one-click override reasons. An optimizer with read-only, structured-only input proposes changes as PRs. A PR merges only when a statistical gate on a sealed, growing, unseen set passes. Promotion and rollback are pointer changes with a canary. Recurring workflows become reviewed declarative tools. Docs are updated in the same PR as the change. The optimizer cannot write to the evaluator, the gate data or its own compute caps.

## Goals vs. Non-Goals

These are proposed from the review and need the author's confirmation. The original four-scope list is not treated as fixed.

* **In-Scope Goals:**
  * Scope 1: a working ops bot on one chat platform that creates labeled, correctly assigned GitHub Issues and answers from `docs/` with file and commit citations.
  * Scope 1 also includes, because later scopes depend on them: a human-owned ownership file, idempotent webhook handling, a decision ID and prompt version on every action, a versioned override-event schema, a one-click reason control, least-privilege tokens, and baseline measurement (proposed vs. final outcome).
  * A data-collection and seed-labeling phase (about 4 to 8 weeks, or until a stated label count) that ends in an explicit go or no-go decision on Scope 3.
  * Scope 3 as a gated, PR-based loop: three data splits, a statistical gate, a path allowlist, a privilege split, a spend cap, a kill switch, a pointer-based rollback and live-override-rate monitoring.
  * Scopes 2 and 4 only if their entry gates (see Key Decisions) are met.
* **Out-of-Scope Non-Goals:**
  * Supporting both Discord and Slack in the first release.
  * Running any optimizer before the minimum labeled-data gate is met.
  * Auto-merge without the safety controls in place.
  * Training on overrides inferred silently from reassignments, or from non-allowlisted authors.
  * Letting any automated process edit the evaluator, the gate data, the ownership file, workflows, secrets or its own caps.
  * Running LLM-generated code with production credentials.
  * Calling Scopes 1 to 3 "recursive self-improvement". Reserve that term for something that meets a defined test.

## Alternatives Weighed

The author has not yet rejected any of these. They are listed with the reason reviewers gave, so that `/egm-draft` has a record. They should be marked "Rejected by author" or "Adopted" once the author decides.

* **Build Scope 3 as specified (nightly DSPy, merge to main on higher accuracy).** Reviewers rejected it as written. The label volume is too low, the gate is statistically meaningless on 30 to 60 items, and the injection path is unguarded.
* **Replace the optimizer with a human editing a routing table or prompt line when a pattern is obvious, plus a weekly report script.** Fits the data volume. Reviewers propose it as the starting point until a few hundred clean labels exist.
* **Retrieve similar past corrected tickets as few-shot examples.** Works from the first correction and needs no gate. It does not rewrite the prompt.
* **Propose changes as a PR that a human merges, instead of auto-merge.** Removes most of the injection and silent-regression risk. It costs review time and means the loop is not fully hands-off.
* **Scope 2 as specified (LLM compiler that overwrites stale sections).** Rejected by most reviewers. A wrong overwrite destroys correct text, and nothing measures "current answer".
* **Scope 2 replacement: docs in git with `status` / `superseded-by` front matter, a docs-update check on PRs, repo and PR search for the bot, and citations by path and commit.** Covers most of the stated goal at a day's work. Failures this baseline cannot cover must be named by the author.
* **Scope 2 reduced: a PR-proposing wiki tool limited to decisions made in threads that never reached a doc.** Keeps a review gate and a revert path.
* **Stuff all of `docs/` into the model's context instead of a vector index.** Removes stale-chunk conflicts. It stops working past a size limit, and per-query token cost rises.
* **Scope 4a as arbitrary Python with LLM-written tests.** Rejected as specified. It runs with credentials, the tests are circular, and the savings are small.
* **Scope 4a as declarative YAML macros over existing typed tools, landed through PRs.** Easier to validate, with no code execution.
* **Scope 4a as a script the bot drafts as a PR on request.** The smallest version.
* **Scope 4b as free-text edits to the proposer and critic prompts.** Rated "scoped prompt tuning" by every lens. Defer until Scope 3 has months of real data.
* **Scope 4b replaced by a bounded search over optimizer configurations.** Measurable and needs no self-modification.
* **Lambda vs. EC2 hosting.** Lambda fits Slack Events API webhooks (with an async hand-off). Discord's gateway needs an always-on host.
* **Plain function calling instead of the OpenAI Agents SDK.** Feasible for a short loop of four tools.
* **Existing integrations for Scope 1** (Slack/Discord GitHub apps, Issue Forms, actions/labeler, CODEOWNERS-style auto-assignment, GitHub Projects automations). They handle deterministic routing. The LLM's unique value is turning a messy thread into a good issue title, body, labels and a guessed owner.
* **Where run logs live:** GitHub Issues in the main tracker (as specified), or a dedicated repo, a labeled and excluded issue type, Actions artifacts or a log file. Reviewers recommended against the main tracker.

## Key Decisions & Staging for Next Steps

### Open decisions the author must make

Decisions 1 to 4 were decided by the author. Decision 5's hybrid model and seniority rule were decided by the author. Decisions 6 to 16 are resolved in the "Resolved decisions 5 to 16" section below, by the Elephant on the author's delegation, and the author may veto them. The list text below is the original question.

1. **Primary goal.** **Decided by author (2026-12-11): demonstrate recursive self-improvement.** The ops bot is the vehicle. When the two conflict, the demonstration wins. Consequence: Scopes 3 and 4 are the point, not optional extras, and each claim of improvement needs a test that can fail (see Problem 2 and Problem 8).
2. **Data source and volume.** **Decided by author (2026-12-11): a simulated ticket environment, with the specifics left to the Elephant.** Proposed specifics below are Elephant proposals for the author to veto. All numbers are untested starting points, not measured values.
   * **Ticket text comes from public data, not from an LLM.** LLM-written tickets are the same model family that will triage them, and the loop could learn the generator's style. Candidate sources found by search (licenses and field contents not verified; check each before use): the [NLBSE 2024 issue report classification set](https://github.com/nlbse2024/issue-report-classification) (3,000 GitHub issues, labels bug / enhancement / question); the [Mendeley "Help Desk Tickets"](https://data.mendeley.com/datasets/btm76zndnt) set (category, priority, reporter, assignee, assignment-change history); the Mozilla Firefox and Core bug sets used as the bug-triage benchmark (`assigned_to` field, 24,214 and 128,215 bugs after filtering per the DeepTriage paper). No dataset found carries assignees for generic GitHub issues, and none of them has a "human overrode the bot" signal, so the simulator supplies both.
   * **The simulator owns the ground truth.** A hidden, versioned policy maps ticket area and priority to an owner, with out-of-office dates. Public tickets are mapped onto the policy's areas (for example Firefox component to simulated service). The policy changes on a schedule (a new teammate, a renamed service, a changed priority rule) so the loop has something to adapt to.
   * **A scripted "human" produces overrides with noise.** It reassigns when the bot's answer differs from the hidden policy, but a stated fraction of overrides (proposed: 25%) happen for reasons unrelated to bot error (vacation, load), and some bot errors go uncorrected (proposed: 30% missed). The human model sets what the demo can show, so it must be written down and versioned.
   * **Volume (revised).** 80 tickets per simulated week (about 16 per working day), 30 simulated weeks per run, so 2,400 tickets, plus 650 for the seed, gate and audit sets. That needs about 3,100 distinct public tickets. NLBSE alone has 3,000, so the Mozilla bug sets are needed. At 80 a week, a 25% baseline error rate and the human model above, about 10 verified labels arrive per week, so a 30-label trigger fires about every 3 weeks and gives about 10 optimizer runs per simulated run. At 40 a week it would give about 5, too few to see drift recovery. Policy drift at weeks 10 and 20. The optimizer is triggered by 30 new verified labels, not a clock.
   * **Splits (proposed).** Seed set for the baseline: 150 tickets. Gate set: 200, refreshed at each drift. Sealed audit set: 300, built once per policy version and never used by the loop. Candidate accepted only on a paired test (paired bootstrap, 95%) with a minimum gain of 4 points on the gate set and no per-area loss above 3 points.
   * **Arms (what makes the result falsifiable).** Run at least 5 seeds of each: (A) frozen hand-written prompt, no loop; (B) retrieval of similar corrected tickets as few-shot examples; (C) the DSPy loop. The demonstration claim is that C beats A and B on the sealed audit set after each drift, at the stated margin and confidence. If B matches C, the finding is that the optimizer is not justified, and the brief should record that outcome as acceptable.
   * **Limits to state in any write-up.** The result shows the loop works on a simulated team with a simulated human. It does not show it works on a real team. Public tickets may appear in the model's training data, so absolute accuracy is inflated and only the arm comparison is meaningful. Policy rules that are too easy to infer from ticket text would make every arm look good.
3. **Chat platform for the first release.** **Decided by author (2026-12-11): simulator adapter only. Real chat integration is deferred to the end, after the loop works.** Consequences: the chat layer is a narrow interface (message in, reply and override events out) so a Slack or Discord adapter can replace the simulator later without touching triage code. The Lambda vs. EC2 hosting choice, Slack's 3-second acknowledgment and Discord's gateway constraint no longer affect the first build. The one-click override-reason UX becomes a field on the simulator's override event. Real-platform identity mapping, signature checks and idempotency for redelivered events are deferred, and the deferral must be listed as a known gap, not dropped.
4. **OpenAI credential and budget.** **Decided by author (2026-12-11): personal ChatGPT subscription login**, the same device/OTP-style flow used in the author's earlier project (Shipyard). Search found OpenAI's "Sign in with ChatGPT" flow for third-party apps, and other SDKs (Pydantic AI, OpenHands) that use it. Findings, not verified against OpenAI's terms:
   * OpenAI's Codex docs recommend an API key, not a ChatGPT login, for CI and other unattended jobs. A report from September 2026 says subscribers can spend plan allowance in participating third-party apps, with a weekly cap per app that stops usage when reached. I found no published terms for unattended use and no rate-limit figures.
   * I found no sign that the OpenAI Agents SDK accepts a ChatGPT login. Pydantic AI has an `openai-chatgpt` provider. This bears on decision 15.
   * Another vendor withdrew subscription-token access for third-party tools in 2026. OpenAI could do the same, so the model provider must sit behind a narrow interface and the experiment must run with an API key unchanged if the login stops working.
   **How Shipyard did it (read from the author's `Shrinet82/shipyard` repo, 2026-12-11).** Shipyard wrote no OAuth code. It installs OpenAI's Codex CLI (`@openai/codex`, pinned to 0.166.0) and runs `codex login --device-auth`, which prints the link `https://auth.openai.com/codex/device` and a one-time code valid for 15 minutes. The person opens the link, signs in and types the code. Codex then stores the login in the home folder of the Linux user that ran it. The agents are Codex processes run by a controller as a separate unprivileged user (`agentrun`), with the platform's secrets blocked from that user. The installer checks the login with `codex login status`. Shipyard also wrote a Codex config with `[features] apps = false`, because its own security notes record that agents otherwise inherited the Codex account's connectors (GitHub, Figma and others). So the RSI provider should be the Codex CLI run as a dedicated unprivileged user, with connectors off, and not a hand-written login flow. Open consequences: the model is reached through an agent CLI, not a raw completion API, so temperature and model pinning may not be controllable, each call starts a process, and DSPy needs a custom language-model wrapper around the CLI. Stage 0 must test all three.
   **Consequences adopted with this decision:** (a) the simulated loop runs on the author's own machine, attended, not in GitHub Actions, because a stored subscription login in CI is unsupported and risky; the "nightly Actions job" in Scope 3 is deferred to the integration stage and will need an API key; (b) runs must be resumable and cache every model response, because a weekly cap can stop a run partway (5 seeds x 3 arms x 30 simulated weeks will be call-heavy); (c) the run budget is a count of model calls per week, set after a measured pilot, not a dollar figure; (d) login tokens are stored outside the repo, never in logs or datasets, and the optimizer process cannot read them; (e) the author owns the credential and its re-login.
5. **Source of truth for "right teammate".** Adopt a human-owned ownership file the optimizer cannot edit? Or let the optimizer learn assignment directly (reviewers advise against it)?
6. **Label source and entry gate for Scope 3.** Which bootstrap method (issue-history backfill, hand-labeled seed set, both)? What minimum verified label count, and what minimum new labels per run? What is the decision rule at the end of the data-collection phase (reviewers floated about 150 verified "bot wrong" examples plus a meaningful baseline error rate)?
7. **Acceptance rule for a candidate prompt.** Choose the split sizes, the statistical test and margin, the per-category definition of "no regression", the cap on gate-set queries per period, and the refresh schedule. Decide whether the sealed audit set exists and who controls it.
8. **Merge policy.** Human-merged PR only? Auto-merge after N clean human-reviewed merges? Auto-merge from day one? Decide the live-drift threshold, window and minimum sample size for automatic revert. Decide who responds when the loop breaks (a named human owner), and what the approval timeout does (reviewers advised that it defaults to reject).
9. **Safety controls into Scope 3.** Confirm that spend caps, kill switch, path allowlist, privilege split, baseline-prompt floor and rollback move from Scope 4 into Scope 3's definition of done. Give each a concrete value (dollar cap per night and per month, candidate cap per run, job timeout).
10. **Scope 2: build, replace or defer.** Choose among the baseline (front matter plus search), a PR-proposing gap-filler, or the compiler as specified. State what the baseline fails to do. Decide whether a measured stale-answer rate gates the work.
11. **Scope 4 split and fate.** Split into 4a and 4b? Defer 4b? Choose a 4a design (Python, declarative macro, or PR-drafted script) and a repeat-detection method with a threshold. Rename 4b honestly or define what would make it recursive.
12. **Success metrics.** Replace "graph climbs" and "acceptance rate improves" with metrics that can fail: live override rate over a fixed window vs. a no-optimizer baseline, accuracy on a fresh unseen set, cost per ticket, latency. Add negative tests to Scope 1's done criterion.
13. **Run-log location.** Keep in the main issue tracker, or move to a dedicated repo, excluded label or artifacts?
14. **Prompt deployment model.** Does the bot load versioned prompt artifacts at runtime (pointer rollback), or are prompts packaged with each deploy (revert plus redeploy)?
15. **Framework choice.** Use the OpenAI Agents SDK, or plain function calling? Decide whether tracing, handoffs or guardrails are needed.
16. **Name.** Keep "RSI agent", or use a plainer product name and reserve "recursive" for a defined test?

### Resolved decisions 5 to 16 (decided by the Elephant on the author's delegation, 2026-12-11)

The author asked the Elephant to decide the remaining technical choices against the constraints already set: goal is to demonstrate RSI, simulator only, ChatGPT subscription login, local attended runs. The author may veto any of them. Numbers are starting points to be replaced after a pilot.

5. **Ownership: hybrid, with seniority.** *(Author decided the hybrid and the seniority rule; the Elephant filled in the mechanism.)* A human-owned `team.yaml` lists areas, owners, roles, seniority ranks and out-of-office dates. The bot reads it. The LLM classifies area and priority. A fixed table turns area into owner. The loop may propose edits to `team.yaml` entries when overrides show an entry is stale, but a proposal is only a request. Applying it needs a person with authority over that area.
   * **Override authority.** Every decision records who last set the assignment (bot rank is lowest). A person may override an assignment only if their rank is equal to or higher than the rank of whoever set it. A junior's override of a senior's assignment is stored as "contested", is not applied, and goes to a review queue for a senior. Only overrides by an area owner or someone senior to the area owner, with the reason "bot wrong", can become training labels.
   * **Dashboard.** A small separate web module, not part of the RSI loop. It edits roster, roles, ranks, area ownership and out-of-office dates, shows the contested-override queue and proposed `team.yaml` edits, and holds the kill switch. Every change is written to an append-only audit log. The optimizer and every automated process have no write path to it. In the simulator stage the dashboard runs locally with no login. Real authentication is deferred to integration and listed as a known gap.
6. **Label source and entry gate.** Labels come from simulator overrides (reason "bot wrong", authorized rank) and a 150-ticket seed set labeled from the hidden policy. The optimizer may run once the seed set exists and 30 new verified labels have arrived since the last run. No run on fewer.
7. **Acceptance rule.** Three splits: train, gate (200, refreshed at each policy drift) and sealed audit (300 per policy version). Scoring is deterministic exact match on area, priority and derived owner. A candidate is accepted if a paired bootstrap at 95% shows a gain of at least 4 points on the gate set and no area loses more than 3 points. At most 5 candidates are scored on the gate set per run. The sealed audit set is read only at each drift boundary and at the end, never to accept a candidate. The baseline is re-run in the same evaluation. Pin the model identifier if the login allows it, and record it. If it cannot be pinned, record the date and treat score changes across dates as suspect.
8. **Merge policy.** In the simulator, accepted prompts are promoted automatically by changing the version pointer, because the experiment measures the gate. A promoted version is reverted if the override rate over the last 60 tickets is more than 8 points above the previous window. At integration, the first 10 promotions need human approval, and approval defaults to reject on timeout. Every meta-level edit (decision 11) and every `team.yaml` edit needs human approval from the start. The author is the named owner when the loop breaks.
9. **Safety controls in Scope 3.** Path allowlist: the optimizer may write only under `prompts/` and `routing/`. It cannot touch the evaluator, the datasets, `team.yaml`, workflows, secrets or its own caps. Privilege split: the optimizer process has no credentials and no repo write access. It reads a structured data file and writes candidate files to a quarantine folder. A separate promoter checks the allowlist, diff size, and tests, then promotes. The human-owned `prompts/baseline.md` is a permanent floor. Caps: 5 candidates per run, a model-call limit per run (start at 1,500, adjust after the pilot), a 2-hour timeout per run, and a weekly call cap. Kill switch: a file flag and a dashboard toggle that stop all automated edits, with a test that proves it works.
10. **Scope 2: deferred.** The first build uses docs in git with `status` and `superseded-by` front matter and a bot search tool that cites file path and commit. Build the compiler only if, over at least 50 simulated onboarding questions, more than 10% cite a stale source. If built, it opens PRs and never overwrites main.
11. **Scope 4: split; 4b is the recursive part.** 4a (skill synthesis) is deferred and, when built, produces a declarative YAML macro over existing typed tools as a PR a human approves. Repeats are detected from tool-call traces (the same 3-or-more-step sequence at least 5 times in 4 simulated weeks). 4b is kept because the goal is to demonstrate RSI. It counts as recursive only if all of the following hold: the thing edited is the optimizer's proposer instructions or configuration; the edit is judged by accuracy gained per 1,000 model calls on simulated drift episodes the meta level has never seen; the evaluator, gate data, caps and rollback are outside its write access; and a human approves each edit. If the result is not better than a frozen proposer, record that and do not call it recursive.
12. **Success metrics.** Primary: sealed-audit accuracy of arm C against arms A and B after each drift, at least 5 seeds, paired, margin of at least 4 points. Secondary: recovery time after drift (tickets until pre-drift accuracy returns), override rate over a trailing window, and model calls per ticket. Meta: accuracy gain per 1,000 calls on unseen episodes against a frozen proposer. Scope 1 negative tests: a message that should create no issue, a duplicate delivery from the simulator, an unknown assignee, an ambiguous thread, and a junior override of a senior assignment that must be blocked.
13. **Run log.** An append-only JSONL ledger under `runs/` with dataset version and hash, prompt version, model identifier and date, seed, candidate diff, per-area scores, test result and call count. A weekly digest is a generated Markdown file. GitHub issues for runs are deferred to integration and go to a dedicated repo.
14. **Prompt deployment.** The bot loads the prompt named in `prompts/ACTIVE` at runtime. Rollback is a pointer change. Every bot decision and override event records the prompt version hash.
15. **Framework.** Plain function calling behind a narrow model-provider interface. The OpenAI Agents SDK is not used, because no support for the ChatGPT login was found. The first task is a spike to confirm that the login works with the provider layer and with DSPy (which runs through other libraries; compatibility is unverified). If DSPy does not work with the login, fall back to a small purpose-written propose-and-evaluate loop, or to an API key.
16. **Name.** Keep "RSI agent" as the project name. Reserve the word "recursive" for a result that passes the test in decision 11.

### Proposed staging (from the reviewers, for the author to accept or change)

The staging below is superseded by the staging in `design_draft.md`, which reflects the simulator-first goal.

1. **Stage 1: Scope 1 plus data foundations.** Build the bot with the ownership file, idempotency, state store, decision IDs and prompt versions, least-privilege tokens, the versioned override schema, the one-click reason control and baseline logging. Add a short glossary and a docs convention (status front matter) that does most of Scope 2's job.
2. **Stage 2: data collection and seed labeling (about 4 to 8 weeks).** Backfill labels from issue history. Hand-label a seed set. Run the ablation (hand-written prompt vs. hand-tuned few-shot vs. later DSPy output) on the labeled data. Measure the baseline error rate, the override rate and the stale-answer rate.
3. **Decision gate.** Go to Scope 3 only if the label gate (Decision 6) is met and the baseline error rate is meaningful. Otherwise keep the loop manual and the bot as it is.
4. **Stage 3: Scope 3 in shadow mode, then PR-gated.** Build the three-way split, statistical gate, privilege split, path allowlist, spend cap, kill switch and pointer-based rollback. Run in shadow mode first. Merge through a PR. Move toward auto-merge only after months of clean history and a human audit of recent merged prompts.
5. **Stage 4: revisit Scopes 2 and 4.** Build Scope 2 only if its gate is met, and then as a PR-proposing tool. Build 4a only if a specific workflow demonstrably repeats, and keep its output behind human review. Defer 4b until Scope 3 has run for months and has a track record of real accepted improvements.

### Items not verified by the reviewers

AWS free-credit terms, OpenAI pricing and rate limits, the current GitHub Actions free-minute allowance, DSPy optimizer behavior in the current release, Discord and Slack API limits, and the team's real ticket volume were taken from reviewer memory or reasoning, not checked. Reviewers had no code to read because the project directory is empty, and none had web access. The numeric estimates (labels per week, token cost per night, confidence intervals) are illustrations and should be replaced with the author's own figures.

### Reviewer status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-codebase-details` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |
| `egm-implementation-readiness` | completed |
| `egm-structural` | completed |
| `egm-inventive-catalyst` | completed |
