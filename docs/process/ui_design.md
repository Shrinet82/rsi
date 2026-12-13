# UI design: `rsi serve`, a local web app (Draft 1, 2026-12-13)

> **Superseded** by `docs/process/product_design.md` (2026-12-13): the user widened the product to self-hosted ticket management. Kept for its review history.

Author: the elephant (full project context). Reviewed by goldfish reviewers before any build.

## 1. Goal and non-goals

**Goal:** a browser UI where a team posts messages in a chat. The bot triages each message inline, people correct or confirm its answers with one click, and anyone can see the bot improving, and why, safely. One command starts it: `rsi serve` serves http://127.0.0.1:8765.

**The one loop the UI must make effortless:** message, then the bot's answer, then a human confirms or corrects, then the gate improves the bot. Every screen exists to serve that loop.

**Non-goals for v1:**
- Slack, Discord or Teams connectors (later; the chat API is shaped so a connector can post into it).
- Multiple workspaces.
- User accounts with passwords.
- Hosting on the internet.
- Editing the gate's rules from the UI.

## 2. Users

- **A poster** writes a message. It is often not a ticket.
- **A triager or owner** checks the bot's answers and corrects them. This is the main user.
- **A lead** watches whether the bot is getting better, and approves changes to the team and the prompt.

In v1 these are roles in `team.yaml`, picked from a name menu with no password. The server binds to localhost by default (section 7).

## 3. Screens

One page with a left rail of four views. It works at 360 px (the rail becomes a bottom bar) and in light and dark themes.

### 3.1 Chat (the default view)

- **One channel feed** (v1 has a single `#triage` channel). There is a composer at the bottom and a "posting as" name menu.
- **Messages appear immediately.** The bot then replies in a thread under each message with a **triage card**:
  - Ticket or not. Area. Owner (avatar plus name). Priority as a coloured chip.
  - **Where each field came from:** "LLM" or "learned from your corrections", as a small badge on that field.
  - **Why:** a collapsible list of the 3 most similar past corrections it used as examples, each linking to its message.
  - **Needs a human:** when the LLM could not answer, the card says so in plain words and asks a person to pick.
- **Actions on the card:**
  - **Confirm (✓):** records the bot's answer as correct.
  - **Correct:** inline menus for area and priority, then Save.
  - **Not a ticket:** for a mislabelled chat message.
  - After an action, the card shows who confirmed or corrected it, and when.
- **Chatter** (not a ticket) gets a faint one-line reply, "not a ticket", that people can overturn.

### 3.2 Queue

- **A table of tickets:** time, short text, area, owner, priority, and status (unreviewed, confirmed, corrected).
- **Filters:** area, owner, priority, unreviewed only.
- **Keyboard triage for speed:** j and k move, Enter confirms, 1 to 3 set the priority, a opens the area menu. This is the fast path for reviewing a backlog.
- **Import:** paste lines or upload a `.jsonl` file to triage a batch, with a progress bar.

### 3.3 Learning (the self-improvement view)

This is the screen that shows the "RSI" story honestly.

- **Progress to the next improvement:** "142 corrections; the gate needs 60 to run". The bar fills as corrections arrive.
- **The bot's recent agreement rate:** the share of reviewed tickets it got right, as a weekly line. It's labelled as biased, because people review mostly the hard cases.
- **Active trust settings,** in plain language: "Priority: the learner is trusted when at least 65% sure. Area: the LLM always decides."
- **Learner share:** the percentage of tickets where the learner decided area or priority.
- **"Try to improve now"** runs `improve` and shows the result as a sentence: "Promoted: the new settings were right 4.1 points more often on 84 corrections the learner had never seen (p = 0.01)", or "Rejected: …".
- **Attempt history:** every attempt with its time, result, gain, p and corrections used.

### 3.4 Settings (lead only in v1, by role)

- **Team:** areas (name, description, owner), people and roles, priorities. Edits are validated, saved to `team.yaml`, and shown as a diff before saving.
- **Prompt:** only the editable region between the markers, with the same validation as `rsi.triage.prompt`.
- **Provider:** model, regions, dry-run switch, and a read-only cost counter (calls and dollars this month).

## 4. Architecture

```
browser (static HTML + JS, no build step) ⇄ JSON API + server-sent events ⇄ rsi.app.Workspace ⇄ rsi-workspace/ (SQLite, YAML)
                                                                             └► Bedrock (or the fake provider)
```

- **Server:** FastAPI + uvicorn in one process (`rsi serve [--port 8765] [--host 127.0.0.1]`). Two new dependencies.
- **Front end:** plain HTML, CSS and one ES-module JS file, served as static files from the package. There's no build step and no framework, and the page is about 30 KB.
- **Live updates:** server-sent events (`/api/events`) push new messages, triage cards and corrections, so several tabs stay in sync.
- **Triage runs in a background worker thread** so posting never blocks. The card shows "thinking…" until the answer arrives (about 1 to 2 s on Nova Lite).
- **Store:** the existing `Workspace`. The connection uses a lock (SQLite on one writer thread).
  - New columns: `tickets.author`, `tickets.channel`, `corrections.by`.
  - A new `confirmations` path: confirming writes a correction equal to the bot's answer, which the gate already counts.
  - Schema migrations are additive `ALTER TABLE ... ADD COLUMN`.

### API (v1)

| Method and path | Purpose |
| --- | --- |
| `POST /api/messages` {text, author} | store and queue for triage; returns the message id |
| `GET /api/messages?before=&limit=` | chat history with triage cards |
| `POST /api/tickets/{id}/confirm` {by} | confirm the bot's answer |
| `POST /api/tickets/{id}/correct` {area, priority, by} | correct it |
| `POST /api/tickets/{id}/not-ticket` {by} | mark as not a ticket |
| `GET /api/tickets?filters` | the queue |
| `POST /api/import` (lines or jsonl) | batch triage |
| `GET /api/learning` | progress, agreement series, settings, history |
| `POST /api/improve` | run the gate |
| `GET/PUT /api/team`, `GET/PUT /api/prompt`, `GET/PUT /api/config` | settings |
| `GET /api/events` | server-sent events stream |

### Data model gap to settle

"Not a ticket" corrections have nowhere to go today. `corrections` needs an area and a priority, and the gate scores only tickets. v1 stores them with `is_ticket = 0` in a new column and excludes them from the gate. A later learner can use them for chatter detection.

## 5. Visual direction

- **Calm, dense and readable:** a chat app's feel (Slack or Linear) rather than a dashboard.
- **System font stack,** 14 px base, 8 px spacing grid, one accent colour, priority chips (P1 red, P2 amber, P3 grey), and owner avatars as initials on a colour derived from the name.
- **Motion only for state changes:** the card fades in, and a correction flips the field.
- **Accessibility:** every action is reachable by keyboard, colour is never the only signal (chips carry text), and live regions announce new triage cards.

## 6. Testing

- **API tests** with FastAPI's TestClient and the fake provider: post, triage, confirm, correct, not-ticket, improve, settings validation, SSE event order.
- **One browser smoke test** with Playwright, optional and not in the default `pytest` run: post a message, see the card, correct it.
- **Existing tests stay green.** `rsi.app` keeps its current API; the server is a thin layer.

## 7. Security and privacy

- **Binds to 127.0.0.1 by default.** `--host 0.0.0.0` requires `--token`, and every request must then carry it (a header or a cookie set from a one-time URL).
- **The name menu is not authentication.** The UI says so, and roles only hide buttons.
- **Message text goes to the model provider.** The settings page states this. There's no telemetry.
- **Prompt edits** are validated by `validate_template`, and the protected (non-editable) part can't be changed from the UI.
- **Message text renders as text,** never as HTML (no XSS).

## 8. Open questions for the user

1. **Single user on one laptop, or a small team on a local network?** This decides whether a token and real names matter in v1.
2. Should one channel be enough for v1, or do teams need several channels from day one?
3. Should "Try to improve now" stay a button, or should the gate also run by itself (for example after every 50 new corrections)?

## 9. Build estimate

About 6 to 8 blocks of 25 minutes:

1. Server and API with tests: 2 blocks.
2. The chat view and cards: 2 blocks.
3. Queue, plus keyboard triage: 1 block.
4. The Learning view: 1 block.
5. Settings: 1 block.
6. Polish and a browser check: 1 block.
