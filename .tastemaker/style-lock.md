# Style lock: RSI web app (locked 2026-12-14)

**Surface:** app shell (people work inside it daily). There is no marketing page. Mood: **technical / builder-facing**, applied to a dense tool, so it is quieter and denser than a landing page would be.

**Direction:** calm, dense, readable, Linear-like. The content is the ticket data. Chrome is hairline borders and one blue accent; colour carries state (status, priority) and always comes with a text label.

## Palette (generated: `generate_palette.py --mood technical --seed 7`, light and dark from the same seed)

| Role | Light | Dark |
| --- | --- | --- |
| text | `#151b23` | `#eaf3fe` |
| muted text | `#5a6472` | `#9aa4b2` |
| bg (content canvas) | `#f2f8ff` | `#070a0f` |
| surface (sidebar, cards) | `#e8eef5` | `#11151a` |
| border (hairline, decorative) | `#d7dde5` | `#1c2126` |
| input border (state, ≥3:1) | `#7d8796` | `#5d6775` |
| primary (buttons, active nav) | `#2f73bc` | `#3276bf` |
| on-primary | `#ffffff` | `#ffffff` |
| link | `#2f73bc` on bg, `#2a68aa` on surface | `#79aef0` |
| danger fill | `#b42318` | `#c0392b` |

**Chips (text on fill, all ≥4.5:1):**

| Chip | Light (text / fill) | Dark (text / fill) |
| --- | --- | --- |
| P1 | `#9f1d2b` / `#fde8ea` | `#ffa3ad` / `#3a1419` |
| P2 | `#7a4f00` / `#fff1cf` | `#f5c76a` / `#33270c` |
| P3 | `#4a5462` / `#e3e9f1` | `#c3cbd6` / `#1d232b` |
| done | `#1f6f43` / `#e3f4ea` | `#7fd4a1` / `#10291b` |

## Color contract (checked with `check_contrast.py`)

- **Text-safe (≥4.5):** text on bg, surface and border; muted on bg and surface; on-primary on primary (light 4.88, dark 4.69); link on bg (light 4.57, dark 8.61); link-on-surface on surface (4.91, 7.96); every chip; white on danger (6.57, 5.44).
- **UI-safe (≥3.0):** input border on bg (3.40, 3.46); primary as a focus ring or active-row accent.
- **Decorative only:** border on bg or surface (hairlines); status dots (always followed by the status word).
- **Never:** primary as body-text colour on surface in light mode (4.18); dark primary as link text (3.91).

## Type

System UI stack (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`), with `ui-monospace` for ticket ids and timestamps only. The strict CSP and the no-download rule rule out Google Fonts; the mood's Archivo and Plex pairing would need self-hosted font files (a later, explicit decision).

- **Scale:** 12, 13, 14 (base) and 16 px; page titles 20; ticket title 22.
- **Weights:** 400 and 600. Line height 1.5 for body, 1.3 for headings.

## Density and spacing

- **Scale:** 4, 8, 12, 16, 24, 32 px.
- **Table rows:** 36 px. Card padding 16–24.
- **Sidebar** 224 px. It becomes a top bar under 760 px.

## Shape and motion

- **Shape:** radius 6 px for inputs and buttons, 8 px for cards; chips are 4 px, not pills. No shadows: hairline borders do the separating.
- **Motion:** colour and background transitions of 120 ms with ease-out, on hover and focus only. No entrance animation on rows (people scan them). `prefers-reduced-motion` removes the transitions.

## Shell mapping

- **Sidebar:** surface, with a hairline on the right.
- **Content:** bg.
- **Active nav row:** primary fill with on-primary text (one treatment everywhere).
- **Hover on inactive rows:** a border-coloured fill.

## Assets

There are no photos or illustrations in v1, because the CSP allows only self-hosted images and the tool earns trust through data. Status uses a dot plus a word. Avatars are initials on a neutral fill (no colour coding, so nothing depends on colour alone).
