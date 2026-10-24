# To-do

Open bugs, missing features and verification tasks. Maintained with the `finish-session` skill: done items are removed (git history keeps them), new findings are added.

_Last updated: 2026-10-24 · uncommitted changes on top of `d47b430`_

## Bugs

_None open._

## Missing features

- [ ] **More dbt models over `byma.candles`:** moving averages, volatility and volume ratios, built on `marts.daily_returns` (traded days and daily returns are done; `marts.index_daily_returns` flags the `M` break).
- [ ] **Scheduler:** trigger `byma-candles` after the close on business days (about 18:30 Buenos Aires). Today this needs an external cron (README "Scheduling").
- [ ] **Alerts:** rules (price or percent-change thresholds, moving-average crosses, volume spikes) evaluated after each load, with results shown in the UI.
- [ ] **Recommendations:** signal-based scoring built on the dbt models.
- [ ] **Charts:** per-ticker price and volume charts, plus a watchlist.
- [ ] **Endpoint discovery script** (optional, from the original plan): download the website's `main.*.js`, extract endpoints and `Options` values, and diff them against `endpoints.py`.
- [ ] **Remove the template `example` source** from `app/etl/sources` and `SOURCES` once it is no longer useful for UI experiments.

## Verification

- [ ] **Weekday live-API workflow:** `.github/workflows/byma-live.yml` (runs `pytest -m live` Mon–Fri at 21:30 UTC) has never run because the repo has no GitHub remote. After pushing, trigger it once with `workflow_dispatch` and confirm it passes.
- [ ] **Calendar page in a browser:** it has unit and component tests but was never seen rendered (no headless browser in this environment). Check shading, legend, glyphs, the day panel, and the 390 px mobile layout.
