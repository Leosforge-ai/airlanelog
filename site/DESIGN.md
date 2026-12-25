# AirLaneLog design system

Written 2026-12-25 on branch `design/visual-system`, identity swapped to the Leosforge kit on `feat/leosforge-identity`. The tokens live in `src/tokens.css` and `src/tailwind-theme.css` (from the kit) and `src/styles.css` (type scale, widths, radii), the same colours in `src/lib/palette.ts` for the tests, the shared components in `src/components/ui.tsx`, `src/components/Comparison.tsx`, `src/components/Logo.tsx` and `src/components/parts.tsx`. `/design` shows the system; `/design/route` is the reference route page on a frozen copy of sample figures. Both exist only in the dev server (`npm run dev`), never in a published build, so frozen figures cannot be mistaken for current ones.

**Identity: the Leosforge "Cut" kit** (chosen by the owner on 2026-12-25; the kit is `leosforge-brand/kit/`, read `kit/BRAND.md`). Airlanelog's mark is the Leosforge block with a climbing cut (level, 45 degrees, level), in the project accent gold. What comes from the kit, and where it lives here:

| Kit file | In this site |
|---|---|
| `tokens.css` | `src/tokens.css`: the colours (light, dark, `data-project`) and the `@font-face` rules. `index.html` sets `<html data-project="airlanelog">`. The file is the kit's, unchanged (the kit's header comment had a star-slash that broke Tailwind; fixed in the kit, leosforge-brand cddd25f, 2026-12-25). |
| `tailwind-theme.css` | `src/tailwind-theme.css`, imported by `src/styles.css`: the Tailwind names (`bg-surface`, `text-ink-2`, `font-display` ...). `styles.css` keeps this site's own type scale, widths and radii. |
| `fonts/*` | `public/fonts/`: Host Grotesk (headings, `--font-display`) and Atkinson Hyperlegible Next (text, `--font-sans`), WOFF2 and the two `OFL-*.txt` licences, credited in the footer. |
| `airlanelog/svg/*lockup-{dark,light}.svg` | `public/brand/`, drawn by `src/components/Logo.tsx` (dark on the masthead, light and dark in the footer by theme). |
| `airlanelog/favicon/*`, `social/social-preview.png` | `public/` (favicon.ico and .svg, apple-touch-icon, icon-192/512, maskable icon, `site.webmanifest`, `social-preview.png`); `index.html` has the icon, manifest, `og:*` and `twitter:*` tags, the images pointing at this site's own `https://airlanelog.leosforge.xyz/social-preview.png`. |
| `preview/palette.json` | not copied; `src/lib/palette.ts` holds the same colours for the tests. |

To take a new version of the kit: copy `tokens.css`, `tailwind-theme.css`, the fonts and the files above, apply the one comment fix, update `palette.ts` and run `tests/palette.test.mjs`, which compares `palette.ts` with `tokens.css` value by value and tests every colour in it. The kit does not define the three group colours, their tints, `note` or `modelled`: those are this site's, carried through the kit file unchanged. Do not redraw, recolour or re-set the mark or the name (BRAND.md, "Do not").

## Direction

Readers: people choosing or thinking about a flight, journalists who want a figure they can quote with its caveats, and the curious public, as often on a phone as at a desk. The feeling: calm, trustworthy, readable. **One clear answer per page, the detail below it.** The old site set every number at the same volume on a dark board; this one sets a hierarchy.

The world borrows from two things every reader knows: **airport wayfinding signs** (a dark frame, a yellow sign with large codes, type built to be read at a glance) and **the facts label** (a headline figure, then hairline rows of what it is made of, each with its share). The sign carries identity and orientation; the label makes uncertainty and filled-in values readable instead of cluttered. Light by default because the reading happens in daylight and on phones; a dark theme follows the reader's system setting.

## Hierarchy per page

| Page | Headline | Secondary | Behind a disclosure (always present, closed or open) |
|---|---|---|---|
| Start | The route search | Busiest routes as route signs; preview note | Window-wide filled-in strip under the day totals |
| Route | CO2e per passenger for the direction, large, with "About" and "(an estimate)", its spread and uncertainty in words and as a strip; the route's own filled-in label, open | Aircraft types in three groups on one axis; then airlines ("operated by") with the note that the aircraft explain most of the difference; not-compared types apart with reasons; ocean gap card on transatlantic routes | Numbers behind each chart; window-wide strip (once, under the headline) |
| Types / airlines | The ranking in one distance band | Listed apart, never ranked, with the reason | Numbers behind the chart; window-wide strip |
| Type / airline page | Name and code; figure per distance band | Type mix, routes | Filled-in shares, open |
| Coverage | Regions by day | Held back, filled in, fuel check, not modelled | Types treated by the check |
| Method, sources, legal | Reading pages at a 68-character measure | | |

## Colour

Light theme (dark values in `tokens.css` and `palette.ts`). Contrast is against the card (#ffffff) unless noted.

| Token | Light | Use | Contrast |
|---|---|---|---|
| `bg` | #f6f5f2 | page ground | |
| `surface` | #ffffff | cards, tables | |
| `sunken` | #ecebe6 | table heads, segmented control, meter track | |
| `ink` | #16171a | text, marks (median diamond, whiskers), the name in the logo | 16.4 on bg |
| `ink-2` | #55575d | secondary text | 6.6 on bg |
| `ink-3` | #66676a | captions, chart labels (smallest text) | 5.2 on bg |
| `line` / `line-strong` | #e1e0db / #8c8c89 | hairlines / control borders, axis | line-strong 3.4 |
| `frame` / `frame-ink` / `frame-ink-2` | #16171a / #f6f5f2 / #a2a3a6 | masthead | 7.1 |
| `mark` / `mark-frame` | #b38700 / #e6b219 | the Airlanelog mark on the page / on the masthead (dark theme: #e6b219 for both) | 3.0 on bg, 9.2 on frame |
| `accent-text` | #816200 (dark: #e6b219) | the accent as text | 5.2 on bg |
| `sign` / `sign-ink` | #e6b219 / #16171a | route sign, selection, current-page bar, skip link | 9.2 |
| `link` | #1a4fc4 | links, focus ring | 7.1 |
| `lower` / `same` / `higher` | #0068a8 / #6a7380 / #c4520a | group symbols and bars only, never text | 5.9 / 4.8 / 4.6 |
| `*-tint` | #e3eff8 / #eceef1 / #fbeadb | the "about the same" band; ink text on tints ≥ 4.5 | |
| `note` | #fff5d1 (border #d9b443) | caution notes | ink 16.4 |
| `modelled` | #8a6d00 | the filled-in stretch of the ocean-gap track | 4.9 |

`tokens.css` also carries the accents of the other four Leosforge projects (`--lf-*`); this site does not use them, and the tests check them anyway (contrast, and that the five marks stay apart for the three dichromacies).

Strategy: restrained. Neutrals carry the page; the gold of the mark is the one accent and only ever a fill behind dark ink, or the mark itself, or (darker) text; blue is for links; the three group colours appear only in marks.

### Colour vision

The owner is colourblind, so no meaning is carried by colour alone. A comparison group is, at the same time:

1. **words** in the group heading ("Clearly lower", "About the same", "Clearly higher") and in every table and aria-label;
2. **a drawn symbol**: triangle down, ring, triangle up (SVG, not Unicode glyphs);
3. **a bar pattern**: solid, hatched, dotted;
4. **a position**: rows are sorted under their heading, and every row shows the route median as a dashed line inside the shaded ±15% band, so left of the band, in it, or right of it says the group.

The colours themselves were checked with the Machado, Oliveira and Fernandes (2009) simulation at full severity, measured as OKLab distance (0.1 = clearly different):

| Vision (light theme) | lower – same | lower – higher | same – higher |
|---|---|---|---|
| typical | 0.12 | 0.30 | 0.18 |
| protanopia | 0.09 | 0.21 | 0.14 |
| deuteranopia | 0.12 | 0.27 | 0.15 |
| tritanopia | 0.08 | 0.29 | 0.22 |
| no colour vision | 0.05 | 0.06 | 0.01 |

The last row is why points 1 to 4 exist. `tests/palette.test.mjs` fails if any text pair drops under 4.5:1 (including the link hover colour and the modelled colour, which labels the ocean gap), any mark, control border or the focus ring under 3:1, any group pair under 0.07 for the three dichromacies (both themes), if two groups share a symbol, pattern, word or side, or if `styles.css` and `palette.ts` disagree, including a `--c-*` colour in `styles.css` that `palette.ts` does not list.

## Type

**Atkinson Hyperlegible Next** (Braille Institute) for text and **Host Grotesk** (Element Type) for headings, the headline figure and the route sign, both SIL Open Font License 1.1 (licence texts `public/fonts/OFL-*.txt`), served from `/fonts/` (two variable woff2 subsets each, about 85 KB for both). Atkinson is chosen for legibility first: characters that cannot be confused (0/O, 1/l/I), which matters for airport codes and figures. Tabular figures everywhere (`font-variant-numeric: tabular-nums` on the body). Host Grotesk is the face of the wordmarks in the kit, so headings and the logo match.

| Token | Size | Line | Weight | Use |
|---|---|---|---|---|
| `text-figure` | 48–72px fluid | 1.0 | 800 | the one headline figure per page |
| `text-title` | 28–40px fluid | 1.12 | 800 | h1 |
| `text-section` | 21–26px fluid | 1.25 | 750 | h2, figure titles that are sections |
| `text-lead` | 20px | 1.5 | 400–700 | page lead, unit next to the figure |
| `text-body` | 17px | 1.6 | 400 | running text |
| `text-small` | 15px | 1.5 | 400–700 | notes, tables, facts |
| `text-caption` | 13px | 1.45 | 400–700 | chart labels, row facts. Nothing smaller. |

## Space and width

Tailwind's 4px scale; in use: 4, 8, 12, 16, 20, 24, 32, 48, 56. More space above a heading than below it (h2: 48px above, 12px below; sections on the route page 56px apart). Cards pad 20px on phones, 24–28px from 768px.

Widths: `--container-read` 42rem (about 68 characters) for all running text, also inside wide pages; `--container-content` 52rem for figure pages (`.wide`); `--container-frame` 72rem for the masthead and footer. Breakpoints: 640px (two columns for lists and facts), 704px (the comparison row goes from stacked to three columns), 1024px (navigation beside the logo instead of its own scrolling row).

## Components

- **Masthead and footer** (`Layout.tsx`): dark frame, logo, navigation with a yellow underline for the current page; on phones the navigation is its own horizontally scrolling row. Footer on the card colour: preview line, licence (PolyForm Noncommercial, source-available, not open source), ODbL notice, font licence, AI marker.
- **PageHeader** (`ui.tsx`): trail, title, lead.
- **RouteSign** (`ui.tsx`): the route as a yellow direction sign, codes large, cities under them, one arrow or a pair for both directions; `size="small"` for lists.
- **HeadlineFigure** (`Comparison.tsx`): one figure, prefix and suffix ("About", "(an estimate)"), the qualifier sentence, a strip with the middle half (box), the method uncertainty (whisker with caps) and the median (diamond), then the facts and, inside the same card, the filled-in label. `stats` shows the middle half and the uncertainty as two labelled values when no sentence says them.
- **FilledIn** (`parts.tsx`, live data) and **FilledInLabel** (`ui.tsx`, generic): the facts label. Kinds assumed for every flight of the window (share 100% in the method block: assumed mass, ground speed as airspeed, modelled load) are listed first as method; everything else follows with its share and a meter, **even at 100%** for this cell (a type flown entirely on a similar model shows 100%). Partial flights and the ocean gap are rows of the same list. Load and seat sources follow in words. Open by default.
- **ComparisonBlock** (`Comparison.tsx`): rows grouped under the three group headings (an empty group says "None of the aircraft types on this route", so the structure never moves); each row has the name (link), flights, days, aircraft and difference to the route, a plot on a shared axis (band, route median, middle half with the group pattern, method whisker, median diamond), the value in kg per passenger with g per km under it, and the row's largest filled-in shares on a line of their own. One axis and a legend at the bottom. `compact` for airlines. Every row's SVG has an aria-label with its numbers and group in words.
- **RankBlock** (`Comparison.tsx`): the same rows in the order given, with gridlines instead of the route band, for rankings within a distance band. From 704px the facts sentence of a row runs under the whole row instead of in the narrow name column.
- **NotCompared** (`Comparison.tsx`) and the "listed apart" sections: a dashed-border box, name and flights on the left, the reason on the right; never on the chart axis.
- **OceanGap** (`ui.tsx`): a track drawn seen, filled in (dashed, in the `modelled` colour), seen, with the share written on it, and the explanation.
- **Note** (`ui.tsx`, class `.note`): full border and tint, never a stripe down one side; `tone="plain"` for asides.
- **Disclosure** (`ui.tsx`, class `.disclosure-strip`): a 44px summary row with a chevron that turns; the detail in small text.
- **Tables** (`table.data`): hairline rows, sunken sticky head, numbers right-aligned in tabular figures, used behind charts ("Numbers behind this chart") rather than next to them.
- **Tabs** (`.tabs`): a segmented control on the sunken colour; the pressed button is a white raised chip with a border.
- **Search** (`input.search`): 48px high, 17px text, 3.3:1 border, 3px focus ring.
- **GroupMark / GroupSymbol / badge**: symbol and words for tables and inline use.
- **KPI row** (`.kpi`): small context figures as one divided strip, not separate tiles.

## Charts

Hand-written SVG, styled from the tokens through classes (`.chart text`, `.axis`, `.grid`, `.muted-text`) and `var(--c-*)` fills, so light and dark work without code changes. No colour is written into a chart. Positions in percent so a chart fills its column at any width; markers are nested SVGs at the percentage position so they keep their shape. The median diamond is narrow (9px) and the middle-half bar 14px high, so a short bar still shows its group pattern on both sides of the diamond. Axes start at zero. Labels never under 12px. Every chart has a role, an aria-label in words, and its numbers in a table behind it.

## Applying it to the pages of `feat/route-comparison-site`

This branch is rebased on that branch (0ead061) and already applies the system to its pages: start, route, types, airlines, type and airline pages, coverage; the method, sources, disclosures and legal pages are restyled through the shared classes. After the reviewer merges that branch to main, `git rebase main` this branch; conflicts can only come from review fixes in the same files. What changed, so a later page can follow the same pattern:

1. `styles.css` and `palette.ts` are replaced whole; every class name the pages use (`.doc`, `.wide`, `.panel`, `.card`, `.banner`, `.note`, `.disclosure-strip`, `table.data`, `.table-wrap`, `.tabs`, `input.search`, `.badge`, `.chart`, `.legend`, `.kpi`, `.muted`) keeps working.
2. `Layout.tsx` uses `Logo` and the new masthead and footer; `Figure.tsx` renders its title as a heading (`level={2}` for figures that are a section of their own) and takes `strip={false}` where an earlier figure on the page already shows the same window-wide strip.
3. Route page: `HeadlineFigure` + `FilledIn` for the headline, `OceanGap` for the gap, `ComparisonBlock` (via `cmpItems`) for types and airlines, the old tables moved into `ChartData`. `RangeChart` was removed; overviews and entity pages use `RankBlock`.
4. `parts.tsx`: `GroupBadge` draws the symbol, `FilledIn` is the facts label, `Box` is a card.
5. Four test assertions in `tests/pages.test.mjs` checked old markup (the Unicode group symbol, the chart as one `<svg role="img">`, the colon after a ranked name); they now check the same intent on the new markup. `tests/palette.test.mjs` is rewritten for the new palette and colour vision.

A new page: wrap it in `<main className="wide">` (figures) or `"doc"` (reading), start with `PageHeader`, give it one headline component, put sections 56px apart with `Section` or `Figure level={2}`, use `Note` for limits and `Disclosure` for detail, and never set a colour or size outside the tokens.
