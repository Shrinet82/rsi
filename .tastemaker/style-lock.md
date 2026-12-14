# Style lock: RSI web app (direction A, "Warm quiet", locked 2026-12-14)

**History:**
- Direction 1 (cool blue, technical seed 7) was **rejected** by the user.
- A was picked from three researched variants (`design/variants/index.html`; sources in `reference-board.md`).

**Surface:** app shell, mode Operate. Dials: variance 4, motion 3, density 7, art direction 6.

**Thesis:** content leads and navigation recedes (Linear 2026). Structure is felt through tone, spacing and hover, not lines. The fields people change most sit under the title (Plane 2026).

## Palette (warm neutral greys plus one indigo accent)

| Role | Light | Dark |
| --- | --- | --- |
| bg (content) | `#fbfaf8` | `#191918` |
| side (dimmer sidebar) | `#f4f3f0` | `#141413` |
| raised (cards, comment bubbles) | `#ffffff` | `#201f1e` |
| ink | `#1c1b19` | `#ecebe8` |
| muted | `#6b6862` | `#a5a29b` |
| faint (ids, times) | `#75716a` | `#8d8a83` |
| line (soft, decorative) | `rgba(28,27,25,.07)` | `rgba(255,255,255,.07)` |
| hover / soft fill | `rgba(28,27,25,.045)` / `.06` | `rgba(255,255,255,.045)` / `.07` |
| accent (links, focus, primary button) | `#5552c8` | links `#a9a6ff`, button fill `#5f5bd8` |
| in progress icon | `#c27c0e` | `#e8a33d` |
| urgent and blocked icon | `#d14d3b` | `#ff7a6b` |
| error text | `#b42318` | `#ffb3a8` |

## Color contract (all checked with `check_contrast.py`)

- **Text-safe:**
  - ink, muted (5.32) and faint (4.65) on bg;
  - dark: muted 6.90, faint 5.11, ink 14.76;
  - white on the accent button: light 6.13, dark 5.28;
  - links: light 5.87, dark 8.03;
  - the urgent chip text: light 6.23, dark 8.74;
  - error text: light 6.30, dark 10.28.
- **UI-safe (icons):** in progress (3.26 light, 8.16 dark) and urgent (4.16 light, 6.91 dark).
- **Decorative only:** lines and hover fills. State is never carried by colour alone: icons and pills always come with their word.

## Type

- **Families:** system UI stack; `ui-monospace` is not used for ids (tabular numerals in faint ink instead). Base 13 px.
- **Sizes:** list rows 13, page heading 14/600, ticket title 22/650 with -0.01em tracking, section labels 11–12 faint.

## Shape, density and motion

- **Shape:** radius tokens `--r-hair` 2, `--r-1` 4, `--r-2` 6 (inputs, nav rows, pills), `--r-3` 8 (raised cards), `--r-4` 12 (empty states, auth card) and `--r-pill`. No shadows except the 1 px ring on raised cards.
- **Rows:** 38 px, borderless, hover fill. Group headers carry a status icon and a count.
- **Motion:** background and colour transitions of 120 ms with ease-out, on hover and focus only. No row entrance animation. Reduced motion removes transitions.

## Shell mapping

- **Sidebar:** `side` fill, no border, workspace mark, nav, then an "Areas" section with counts, and the user at the bottom.
- **Active nav row:** a soft fill (`.07`) with ink text, not the accent.
- **Top bar:** shares `bg`, no hairline.
- **Ticket page:** a document column (max 760 px), property pills under the title (inline selects that save on change; a Save button when JS is off), and a right rail of Details and Links.
- **Activity tabs:** All, Comments and History, chosen by `?tab=` (server-side).

## Assets

- **Images:** none (the CSP allows only self-hosted images).
- **Status icons:** CSS circles (open: ring; in progress: half fill; blocked: red ring; done: filled; won't do: grey ring with a slash).
- **Priority:** three bars.
- **Avatars:** initials.
