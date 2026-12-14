# Reference board

Created: 2026-12-14 (after the user rejected the first direction)
Mode: Operate
Design read: a self-hosted ticket system for small engineering teams, mode Operate, lane "calm instrument", dials: variance 4, motion 3, density 7, art direction 6.
Sourcing: viewed via web search and fetch on 2026-12-14.

## What was wrong with direction 1 (rejected)

- **A cool, blue-tinted canvas (`#f2f8ff`):** exactly the "cool, blue-ish hue" Linear moved away from in March 2026.
- **A grey sidebar slab that competed with the content.** A full-width primary fill on the active nav item made navigation the loudest thing on screen.
- **A hairline under every row and every section:** structure was seen, not felt.
- **Properties isolated in a right rail as a form with a Save button,** so the key fields were not where the eye goes.

## Quality bar

- **[Linear, "behind the latest design refresh"](https://linear.app/now/behind-the-latest-design-refresh) (2026-03-12):**
  - Warmer, less saturated greys.
  - The sidebar is "a few notches dimmer", so content takes precedence.
  - Fewer, softer separators ("structure should be felt not seen"), and fewer, smaller icons.
  - "Don't compete for attention you haven't earned."
- **[Linear, "how we redesigned the Linear UI"](https://linear.app/now/how-we-redesigned-the-linear-ui) (2024):**
  - Themes come from three inputs (base, accent, contrast) in LCH.
  - Surfaces are opacities of black and white.
  - A display cut for headings, the regular cut for everything else.
- **[Plane, "meet the new work item detail page"](https://plane.so/blog/meet-the-new-work-item-detail-page) (2026-04-23):**
  - The most-edited properties (state, priority, assignee) sit directly under the title.
  - Secondary properties are grouped into collapsible sections.
  - Activity uses tabs (All, Comments, History).
  - Static metadata is one compact line.
  - "Group what belongs together. Promote what matters most. Collapse what can wait."
- **[Huly cards (SaaSFrame)](https://www.saasframe.io/examples/huly-cards) (captured 2026-01-07):**
  - A dark left tree for spaces.
  - Table columns: title, status and responsible person.
  - View switchers top left; search and a Filter button top right.

## Borrow

- **Palette and material:** Linear 2026, giving warm neutral greys, a dimmed sidebar and surfaces by tone, not lines.
- **Hierarchy:** Plane 2026, putting the key properties under the title, collapsing secondary ones, and using activity tabs.
- **Layout:** Huly, with view switchers and filter chips in one toolbar row above the list.

## Avoid

- Cool blue-tinted canvases and full-width coloured nav fills.
- A hairline on every row.
- Property forms with a Save button where inline pickers would do.
- Generic dashboard cards.

## Directions to compare (variant picker: `design/variants/index.html`)

| Direction | Lane | What differs (layout, density, interaction) |
| --- | --- | --- |
| A. Warm quiet | Linear 2026 | Warm off-white canvas, a dimmed sidebar that blends in, borderless rows that show structure on hover, properties as inline pills under the title, activity tabs. Density 7. |
| B. Graphite | Huly / dark-first | Dark by default, a near-black sidebar tree with sections, a toolbar with view switch and filter chips, compact 32 px rows, monospaced ids, keyboard hints. Density 9. |
| C. Paper | Notion / editorial | Document-first: a white page with a centred 720 px column, a serif title, properties as a two-column definition list, comfortable 44 px rows, comments as a thread. Density 4. |
