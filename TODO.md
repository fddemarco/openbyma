# To-do

Open bugs, missing features and verification tasks. Maintained with the `finish-session` skill: done items are removed (git history keeps them), new findings are added.

_Last updated: 2026-12-10 - branch `claude/project-thread-lsoib5`_

## Bugs

None open.

## Verification

- [ ] **First Google Cloud deploy:** `infra/gcp` passed offline checks only (mocked plan tests, Checkov). Follow `infra/gcp/README.md`, then check: sign-in through IAP, the startup restore from GCS within the 240 s startup probe, a pipeline run from the UI, the Recover button starting the Cloud Run job, and the Saturday schedule. Watch the app's memory (2 GiB) with a full warehouse.

## Missing features

- [ ] **CEDEAR B-class tickers:** the mapping lists second lines such as `AAPLB`, `ABNBB`, `ABTB` next to `AAPL`, `ABNB`, `ABT` (same US ticker, no ratio). Find out what they are on BYMA (a different CEDEAR program or class) and either estimate their ratio the same way or skip them in the sync.
- [ ] **Scheduler:** trigger `byma-candles` after the close on business days (about 18:30 Buenos Aires), then `POST /api/transform/run`, then the `indicators` pipeline (id 2), in that order. Today this needs an external cron (README "Scheduling") and three manual steps.
- [ ] **More alert rules:** volume spikes, and moving-average crosses other than the summary's trend rule. (Email and Telegram channels and the check after each BYMA / indicators load are done.)
- [ ] **Bookkeeping, what's left:** My instruments shows positions, average cost, realized and unrealized results and a result history per instrument from the Holdings trades. Missing: dividends, splits, and results in one currency (trades in USD on a peso line are valued as if in pesos; ARS and USD totals are shown apart).
- [ ] **Search by company name and local ticker:** `GET /api/search` and the header `TickerSearch` already have `name` and `local_symbol` fields, but they are always null: only BYMA tickers are loaded. Load company names (the BYMA `instruments-for-header-search` endpoint returns a `description`; `BymaClient.search` already calls it) and, for CEDEARs, the underlying's home-exchange ticker. Then add prefix matching on them in `app/routers/search.py` (set `matched` accordingly).
- [ ] **Better buy/sell targets:** the targets in `app/targets/` are statistical bands (volatility by default, trend, ATR), at horizons 2, 4, 8 and 16 bars. Next steps to decide: targets from the portfolio optimizer (expected returns of the chosen strategy), from mean reversion (z-score / half-life) or support and resistance (Donchian, pivots), a calibration report over many past analysis dates (the hit rate is computed per date today), and configurable horizons in the UI (the API takes `horizons`).
- [ ] **Recommendations:** signal-based scoring built on `analytics.indicators` (regimes, momentum, mean reversion) and the portfolio allocation.
- [ ] **More portfolio tools:** benchmark tracking and Black-Litterman views (skfolio `BenchmarkTracker`, `BlackLitterman` prior), transaction costs and turnover limits in the backtest, and saving a chosen allocation to compare later against the trackio runs.
- [ ] **Longer history for indicators:** the YTD load (~200 bars) leaves `sma_200`, `momentum_12_1`, `max_drawdown_252` and `vol_regime_pctile` mostly empty. Backfill with `make byma-candles ARGS="--since 2024-11-01 --full-refresh"` (up to 730 days), then `make dbt-build && make indicators`, and update README "What's loaded".
- [ ] **Turnover counts both legs of a trade:** the strategy backtest adds |buy| + |sell| to `traded`, so a full switch from one asset to another counts as 200% turnover. Decide whether to report one-way turnover (half) and whether `cost_rate` is meant per leg.
- [ ] **Incubation for predefined strategies:** only saved custom strategies get a live track. Consider a fixed start date for the predefined ones (the day this app first saw them) so the email can report their live record too.
- [ ] **Sweep more than one rule at once** (a small 2-D grid shown as a heatmap with Vega-Lite), and a sweep over the replay start year.
- [ ] **Endpoint discovery script** (optional, from the original plan): download the website's `main.*.js`, extract endpoints and `Options` values, and diff them against `endpoints.py`.
- [ ] **Remove the template `example` source** from `app/etl/sources` and `SOURCES` once it is no longer useful for UI experiments.
- [ ] **Convert older modules to Google-style imports:** most routers, `app/etl` and the BYMA source still use `from module import Name` (see "Imports" in `CLAUDE.md`). Convert them when they are next changed.

## Verification

- [ ] **Telegram alerts live:** the bot call was tested against a mocked Telegram API only. Create a bot with @BotFather, set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` (and as the `TELEGRAM_BOT_TOKEN` secret / `TELEGRAM_CHAT_ID` variable for the weekly workflow), turn **Send** on for a rule and press Check now with "Send what fires". The Cloud Run deploy (`infra/gcp`) does not pass the two settings yet: add them as a Secret Manager secret and an env var next to `GMAIL_APP_PASSWORD` in `app.tf` and the weekly job.
- [ ] **Holdings strategies started before the starting-weights change:** their incubation rows have no stored weights, so they keep replaying today's holdings until a rule changes (which restarts the track). Re-save them if the drift matters.
- [ ] **Alerts and My instruments on real data:** checked on the synthetic test warehouse only (BYMA and Yahoo random walks). After the next load, add a few alerts from presets, press Check now on the Alerts page, and check the messages, the weekly email section and the Summary tab's result chart. The signal-count alerts need the `signals_*` columns from the indicators pipeline.
- [ ] **Signal groups on real data:** the votes, the decorrelation (`analytics.signal_groups`) and both methods were checked on synthetic random walks only (BYMA was unreachable from the sandbox). After the next `indicators` run, open the Signals page in both methods: check the groups make sense, how many votes the statistical method leaves non-neutral on trending tickers, that SMA 200 and 12-1 momentum don't leave the long horizon empty while history is short, and tune the 0.6 correlation and the default horizons (20, 50, 200). The Ichimoku spans are compared as stored; check whether `senkou_a` / `senkou_b` hold the value plotted at the bar (shifted 26 bars) as TradingView's rule assumes.

- [ ] **Strategy analytics on real data:** the deflated Sharpe ratio, bootstrap ranges, sweeps and the new predefined strategies were checked on random-walk prices only. After the next weekly load, open the Strategies page and check that dual momentum finds EFA, EEM and IEF (default Yahoo ETFs), that inverse volatility and HRP differ from equal weight when holdings are more than 4 (with 3 holdings the 25% cap makes all three identical), and that the summary's "Strong trends" list is short and sensible.

- [ ] **Yahoo screener, fundamentals and earnings live:** daily candles were checked live (2026-12-06). The screener, `get_info` and `get_earnings_dates` need Yahoo's cookie and crumb (`fc.yahoo.com`, `finance.yahoo.com`), which the Claude sandbox could not reach. Check them on the first GitHub run: `instruments` should hold about 500 `most-traded` rows and `fundamentals` / `earnings` should fill.
- [ ] **Summary email with real data:** the builder was checked on 4 US tickers and with synthetic tests; earnings and fundamentals sections were never filled from live Yahoo data (see the item above). After the first full weekly run, open the Summary page, check the reading time stays under 10 minutes, tune the defaults (liquidity floor, z-score floors, profile thresholds), and send a test email (Gmail app password in `.env`) to check how Gmail renders it.
- [ ] **Yahoo units for `dividend_yield` and `debt_to_equity`:** the fundamentals profiles assume both are in percent (recent Yahoo answers); confirm on live rows and adjust the default thresholds if not.
- [ ] **First weekly workflow run:** add the secrets and variable (README "Weekly workflow"), run it by hand from the Actions tab, then `make pull-data` locally and check the Calendar page.

- [ ] **Weekday live-API workflow:** `.github/workflows/byma-live.yml` (runs `pytest -m live` Mon–Fri at 21:30 UTC) has never run because the repo has no GitHub remote. After pushing, trigger it once with `workflow_dispatch` and confirm it passes.
- [ ] **New pages in a browser:** the Calendar, Indicators, ticker (`/indicators/GGAL`) and Portfolio pages have component tests with the chart library mocked, but were never seen rendered. A headless Chromium is now available through the project Playwright MCP server (`.mcp.json`); use it with `make dev` running. Check candlesticks, volume, overlays and panes, pattern markers, the target cone, the ⓘ tooltips (hover, click, Escape), the search combobox, the equity chart and weights table, and the 390 px mobile layout.
- [ ] **trackio dashboard embed:** `make trackio` serves http://localhost:7860 (checked: HTTP 200) and runs are logged to `data/trackio`, but the iframe on the Portfolio page was not seen in a browser. If the dashboard refuses to be framed, keep only the link.
- [ ] **Project Playwright MCP server in Claude Code:** `.mcp.json` runs `playwright-mcp` from `frontend/node_modules` with Chromium stored in the project (`PLAYWRIGHT_BROWSERS_PATH=0`, downloaded by `make install`). It was tested by driving it over stdio, not yet loaded by Claude Code. Restart Claude Code, approve the `playwright` server, and confirm `browser_navigate` works. The old user-level entry in `~/.claude.json` (it expects Chrome at `/opt/google/chrome`) can be removed with `claude mcp remove playwright -s user`.
