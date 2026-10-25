---
name: choose-chart
description: Pick the visualization tool for a UI chart (lightweight-charts, Vega-Lite or plain HTML/Tailwind) and build it with the project's conventions. Use before adding or changing any chart, plot, sparkline, heatmap or data graphic in the frontend.
---

# Choose the visualization tool

The frontend has two chart libraries. Pick one from what the chart has to do, not by habit. Then load the `dataviz` skill for form, color and mark rules, which apply whatever the tool.

## Decision

| The chart is… | Use | Why |
|---|---|---|
| Price over time: candles or OHLC, volume, indicator overlays, synced sub-panes, pan/zoom over many bars, a trading-day axis without weekend gaps | **lightweight-charts** (`PriceChart.vue`) | TradingView's library: panes, crosshair, time scale and performance are built in. Vega would need hand-built vconcat, shared selections and zoom. |
| A few time series users zoom and pan, on the same time scale as the ticker chart (equity curves) | **lightweight-charts** (`EquityChart.vue`) | Same interaction model as the ticker page. |
| Anything statistical or categorical: bars, histograms, scatter (efficient frontier, risk vs return), heatmaps (correlation matrix), box plots, faceted small multiples, layered annotations | **Vega-Lite** (`VegaChart.vue`) | A short declarative spec with scales, legends, tooltips and faceting built in. SVG output can be tested in jsdom. |
| One number, a few numbers, a ranking, or a bar inside a table cell | **Plain HTML + Tailwind** (stat tiles, tables, inline width bars as in the Portfolio weights table) | No chart is the clearest chart. Use the calendar's `SHADES` ramp for magnitude. |
| A month or day grid | **Plain HTML** (`CalendarMonth.vue`) | It's a layout, not a plot. |

If two fit, prefer the one the page already uses. Don't mix both libraries in one chart.

## lightweight-charts (v5)

- Wrap it in a component under `src/components/`. Create the chart in `onMounted` with `createChart(el, { autoSize: true, ... })`, rebuild on prop changes, and `chart.remove()` in `onBeforeUnmount`.
- Series: `chart.addSeries(LineSeries | CandlestickSeries | HistogramSeries, options, paneIndex)`; markers with `createSeriesMarkers`; reference levels with `series.createPriceLine`.
- Times are `"YYYY-MM-DD"` strings; drop null points before `setData`. `setData` throws unless times strictly increase, and the mocked tests can't catch that: test the point-building helper on unsorted or duplicate input, or assert the order in the API test.
- Pane heights: `pane.setHeight` must run after the container has its final height. A height bound to the number of panes changes only after Vue's next render, so call it after `nextTick` and confirm the result in the browser.
- Legend: build it in HTML above the chart, with values updated from `subscribeCrosshairMove`.
- Tests: `vi.mock("lightweight-charts")` (jsdom has no canvas) and assert on the `addSeries` calls (kinds, pane indexes). `TickerView.test.ts` is the example.

## Vega-Lite (v6, through vega-embed)

- Render with `<VegaChart :spec="spec" label="…" :height="240" />`. The component applies the shared theme (`VEGA_CONFIG` in `lib/vega.ts`: categorical palette, slate ink, top legends), uses `width: "container"`, the SVG renderer, tooltips on, and no action menu.
- Build specs in `src/lib/*.ts` as typed `TopLevelSpec` functions of API data, with unit tests on the spec (fields, encodings, data). The page only passes data in, and shaping stays in the backend's SQL.
- Inline the data with `data: { values: rows }`, and give every encoding an explicit `type` and a readable `title`.
- Tooltips: add `tooltip` encodings on every mark (dataviz: hover by default).
- Tests: render `VegaChart` and query the SVG (`.mark-rect.role-mark path`, `.mark-line`, …). `src/test/setup.ts` stubs the canvas context so Vega measures text by estimate. `VegaChart.test.ts` is the example.
- `VegaChart` imports `vega-embed` dynamically, so Vega (~250 kB gzipped) loads only on pages that draw with it. Don't import `vega` or `vega-embed` statically elsewhere; type-only imports from `vega-lite` are fine.
- Specs must be plain JSON: no functions or class instances. The component JSON-clones them because vega-embed can't clone Vue proxies.

## Conventions for every tool

- Colors: categorical series take `SERIES_COLORS` (`lib/indicators.ts`) in a fixed order per entity, never by position in the current selection. Past eight series, add a dash pattern or facet instead of a new hue. Magnitude uses one hue (`SHADES` in `lib/calendar.ts`). Up and down use `UP_COLOR` / `DOWN_COLOR`.
- Identity is never conveyed by color alone: show a legend for two or more series, direct labels where there are few, and icons with text for status.
- Each chart needs an accessible name (`label` / `aria-label`) and the same data reachable as a table or readings panel.
- One y-axis per chart. Two measures with different units go in two panes or charts.
- Explain unfamiliar measures with an ⓘ `HelpTip` (`InfoTip` for indicator catalog entries).
- Check the rendered result in the headless browser ("Verify in a browser" in the `run-dev` skill) before calling it done; tests only cover the wiring. Screenshot the chart element, read the console, and check pane heights and the 390 px layout.
