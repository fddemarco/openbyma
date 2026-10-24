# To-do

Open bugs, missing features and verification tasks. Maintained with the `finish-session` skill: done items are removed (git history keeps them), new findings are added.

_Last updated: 2026-10-24 · up to commit `b58b4cd`_

## Bugs

- [ ] **dbt build fails.** `transform/` still has the template's sample models (`stg_orders`, `daily_revenue`) reading `raw.orders`, which only the `example` source creates, so `make dbt-build` and `POST /api/transform/run` fail. Replace them with BYMA models (see Missing features) and remove the samples.
- [ ] **Snapshots after the close duplicate closing values.** On weekdays after 17 hs, BYMA keeps the final values in quotes and panels, so every scheduled `byma-snapshots` run appends the same closing snapshot again. Fix: check BYMA's `market-open` endpoint in `byma_snapshots_source` and skip `quotes`/`panels` when closed (still refresh `instruments`).
- [ ] **Stale cursor for series whose last bar is all-zero.** A series whose newest bar was all-zero keeps its cursor at that date (e.g. `DGCED`, stuck at 2026-04-07), so every run re-fetches the whole window since then and logs the same "dropped 1 all-zero bar(s)" warning again. Fix: advance the series' incremental state past dropped bars, or warn only about bars newer than the stored cursor.

## Missing features

- [ ] **dbt models over `byma.candles`:** traded-day filter (`volume > 0`), returns, moving averages, volatility, volume ratios; handle the index `M` series break on 2026-10-21.
- [ ] **Scheduler:** trigger `byma-candles` after the close and `byma-snapshots` during market hours (10–17 hs Buenos Aires, business days). Today this needs an external cron (README "Scheduling").
- [ ] **Alerts:** rules (price or percent-change thresholds, moving-average crosses, volume spikes) evaluated after each load, with results shown in the UI.
- [ ] **Recommendations:** signal-based scoring built on the dbt models.
- [ ] **Charts:** per-ticker price and volume charts, plus a watchlist.
- [ ] **Endpoint discovery script** (optional, from the original plan): download the website's `main.*.js`, extract endpoints and `Options` values, and diff them against `endpoints.py`.
- [ ] **Remove the template `example` source** from `app/etl/sources` and `SOURCES` once it is no longer useful for UI experiments.

## Verification

- [ ] **Intraday candles during a session:** run `make byma-candles ARGS="--symbols GGAL --resolution 5"` on a weekday between 10 and 17 hs. Outside market hours the API answers 1/5/60-minute requests with daily bars (skipped with a warning); check whether real intraday bars appear for the current day.
- [ ] **Calendar page in a browser:** it has unit and component tests but was never seen rendered (no headless browser in this environment). Check shading, legend, glyphs, the day panel, and the 390 px mobile layout.
