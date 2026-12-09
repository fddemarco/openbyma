# Visual identity

OpenBYMA should look like a calm, precise research tool. Navy ink on a neutral paper, one blue for
anything you can act on, and a gain/loss pair that stays readable for colorblind readers. The data
is the loudest thing on screen; the chrome stays quiet.

The identity sheet (mark, palette, type, gain/loss, app mockups) lives in the project's Claude
artifact "OpenBYMA visual identity". This file is the reference for code.

## Mark and name

- **Mark:** two daily candles on a rounded tile, the second closing higher in the accent. The
  candle is the unit every chart in the app is built from. Component: `BrandMark.vue`; below
  20 px it drops the wicks so the bodies stay crisp. Favicon: `frontend/public/favicon.svg`.
- **Name:** "OpenBYMA", one word, Inter semibold, slightly tight tracking (`BrandWordmark.vue`).
  No second color or mixed weights inside the name.
- In dark mode the tile flips to the light ink and the candles to the surface and the light-mode
  accent (`--color-mark-up`).

## Color tokens

Defined once in `frontend/src/style.css` as CSS variables (`--obm-*`), exposed to Tailwind as
semantic utilities (`bg-surface`, `text-ink-2`, `border-line`, `text-gain`...). Components never use
Tailwind's raw palette (`slate-500`, `indigo-600`, `bg-white`); `src/lib/tokens.test.ts` fails if
they do. Contrast is against the surface unless noted.

| Token | Light | Dark | Use |
|---|---|---|---|
| `paper` | `#f5f7f9` | `#0b121c` | page background |
| `surface` | `#ffffff` | `#111a26` | cards, header, inputs, chart background |
| `sunken` | `#eef1f4` | `#0e1621` | hover rows, closed days, wells |
| `ink` | `#14233a` (15.8:1) | `#e6edf5` (14.8:1) | primary text |
| `ink-2` | `#4b5b70` (6.9:1) | `#a3b1c2` (8.0:1) | secondary text, table headers, axis labels |
| `ink-3` | `#5a697e` (5.2:1) | `#8796a8` (5.8:1) | hints, placeholders, disabled-looking text |
| `line` | `#d5dde6` | `#24324a` | card borders, table header rules |
| `line-soft` | `#e7ecf2` | `#1b2738` | row dividers |
| `line-strong` | `#7d8ca0` (3.4:1) | `#5d6f88` (3.4:1) | input and button borders (WCAG 1.4.11 asks 3:1) |
| `accent` | `#1c5fa8` (6.5:1) | `#7fb6ec` (8.2:1) | links, primary buttons, active nav, focus ring |
| `accent-strong` | `#164d8a` | `#a6cdf3` | hover on accent |
| `accent-soft` | `#e3eefa` | `#17304d` | selected rows, highlighted options |
| `on-accent` | `#ffffff` | `#0b121c` | text on an accent fill |
| `gain` / `loss` | `#0b6e52` (6.2:1) / `#b23a22` (6.0:1) | `#4cc79f` / `#ff8a70` | text of signed changes |
| `gain-mark` / `loss-mark` | `#1a8a6a` / `#d1492f` | `#22a884` / `#ef6447` | bars, candles, chart marks |
| `gain-soft` / `loss-soft` | `#e1f3ec` / `#fbe7e2` | `#12342b` / `#3d1d17` | tinted backgrounds |
| `ok`, `warn`, `danger`, `info` (+ `-soft`) | | | status: run results, coverage, notices, errors |

Rules:

- **Gains and losses are market direction; ok/danger are status.** A failed run is `danger`, a
  falling price is `loss`. They share values today but are separate names so either can move.
- **Never color alone.** A signed change shows its sign and an arrow (`SignedChange.vue`, or the
  `arrow` filter in the email). Status shows an icon or a label next to its color.
- The gain/loss mark pair passes the dataviz palette validator (CVD separation 10.2 light, 10.6
  dark). Red-green pairs can't do better than that for protan and deutan readers, which is why the
  arrow is required.
- Every text token passes WCAG AA (4.5:1) on `surface`, `paper` and `sunken` in its mode.

## Dark mode

- `lib/theme.ts` sets `data-theme="light|dark"` on `<html>` from the saved choice
  (`localStorage["openbyma-theme"]`) or the OS. `index.html` sets it before first paint, so there's
  no flash. The header toggle cycles System, Light, Dark.
- Dark values are chosen step by step for the dark surface, not inverted.
- Tailwind's `dark:` variant follows the same attribute, but prefer tokens: a component written
  with tokens needs no `dark:` classes.

## Charts

- Canvas and SVG charts can't read CSS variables, so `lib/theme.ts` holds their literal colors
  (`CHART_PALETTES`) and the shared lightweight-charts options (`chartChrome()`). Vega-Lite uses
  `vegaConfig()` from `lib/vega.ts`. Charts watch `activeTheme` and rebuild when it changes.
- Series hues come from `SERIES_COLORS` in fixed slot order (the dataviz skill's validated set).
  Libraries store the light hex; charts pass it through `themedColor()` to get the same slot's
  dark step.
- Benchmarks and reference series use `muted`, dotted. Gains and losses in charts use `up`/`down`.
- Magnitude uses one hue (the blue ramp); dark mode runs it from dark to light.

## Type

- **Inter** (variable, self-hosted through `@fontsource-variable/inter`, with the optical-size axis)
  for everything. Large titles tighten automatically through `opsz`.
- Scale (px, line height): page title 24/32 semibold, section 16/24 semibold, body 14/20,
  small 12/16, figures 13/18.
- Numbers that stack in a column use the `.num` class (tabular figures). Don't use monospace for
  data.
- Sentence case everywhere. No all-caps labels in new work.

## Spacing, shape and depth

- Tailwind's 4 px scale. Cards pad 16 px (`p-4`); page sections are 16-24 px apart.
- Radius: 6 px for controls (`rounded-md`), 8 px for cards (`rounded-lg`), full for pills.
- Depth comes from borders and the paper/surface step, not shadows. Shadows only on floating
  layers (dropdowns, dialogs).
- Focus: a 2 px accent outline with a 2 px offset on every focusable element (`:focus-visible` in
  `style.css`). Never remove it without a replacement.
- Layout targets laptop widths (about 1280 px); content is capped at `max-w-6xl`.

## Email

The weekly email uses the light tokens as literal hex (`EmailPalette` in
`backend/app/summary/render.py`), since email clients don't support CSS variables. The template
must not contain hex colors of its own (a test checks). Inter is listed first in the font stack;
clients without it fall back to the system sans.

## Voice

Precise and calm, like a good research note. Plain verbs, sentence case, the uncertainty said out
loud. The app reports and explains; it never cheers, warns in capitals or hints at a tip.

- Write "What would have happened, not a forecast.", not "This strategy beats the market!"
- Write "Watchlist, not a buy list.", not "Top picks for this week".
- Errors say what happened and what to do: "No BYMA data for Nov 10: the market was open, the load
  failed. Reload it."
