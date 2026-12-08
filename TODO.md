# To-do

Open bugs, missing features and verification tasks. Maintained with the `finish-session` skill: done items are removed (git history keeps them), new findings are added.

_Last updated: 2026-10-25 · uncommitted changes on top of `c3f4753`_

## Bugs

- [ ] **Runs stuck in `running`:** a process killed mid-run (Ctrl+C, a GitHub job timeout) leaves its run `running` forever. With runs in Neon, the workflow's timeouts make this more likely. Mark stale `running` runs as failed on startup or before a new run of the same pipeline.

## Verification

- [ ] **First Google Cloud deploy:** `infra/gcp` passed offline checks only (mocked plan tests, Checkov). Follow `infra/gcp/README.md`, then check: sign-in through IAP, the startup restore from GCS within the 240 s startup probe, a pipeline run from the UI, the Recover button starting the Cloud Run job, and the Saturday schedule. Watch the app's memory (2 GiB) with a full warehouse.

## Missing features

- [ ] **CEDEAR B-class tickers:** the mapping lists second lines such as `AAPLB`, `ABNBB`, `ABTB` next to `AAPL`, `ABNB`, `ABT` (same US ticker, no ratio). Find out what they are on BYMA (a different CEDEAR program or class) and either estimate their ratio the same way or skip them in the sync.
- [ ] **Ticker page for CEDEARs without indicators:** the BYMA / NYSE comparison shows, but the rest of the page is an error box until the `indicators` pipeline has run for that ticker. Show the price chart from the candles alone.
- [ ] **Scheduler:** trigger `byma-candles` after the close on business days (about 18:30 Buenos Aires), then `POST /api/transform/run`, then the `indicators` pipeline (id 2), in that order. Today this needs an external cron (README "Scheduling") and three manual steps.
- [ ] **Alerts:** per ticker, a low and a high price to buy and to sell at (prefilled from the ticker page's buy/sell targets), checked after each `byma-candles` load, with a history shown in the UI. Notify through a Telegram bot first: it only needs `TELEGRAM_BOT_TOKEN` and a chat id in `.env`, and one HTTPS call. Email (SMTP settings, deliverability) can be a second channel behind the same `Notifier` protocol. Later rules: percent-change thresholds, moving-average crosses, volume spikes (the columns exist in `analytics.indicators`).
- [ ] **Bookkeeping:** record buys and sells (ticker, settlement, date, quantity, price, fees, currency) in SQLite, and show positions, average cost, realized and unrealized gains and losses (marked to the latest close in `analytics.indicators`), and a trade history page. Dividends, splits and ARS/USD conversion are open questions.
- [ ] **Bookmarks (watchlist):** bookmark tickers from the ticker page, the Indicators table and the search box, stored in SQLite; a filter on the Indicators page and a watchlist list for quick review.
- [ ] **Search by company name and local ticker:** `GET /api/search` and the header `TickerSearch` already have `name` and `local_symbol` fields, but they are always null: only BYMA tickers are loaded. Load company names (the BYMA `instruments-for-header-search` endpoint returns a `description`; `BymaClient.search` already calls it) and, for CEDEARs, the underlying's home-exchange ticker. Then add prefix matching on them in `app/routers/search.py` (set `matched` accordingly).
- [ ] **Better buy/sell targets:** the targets in `app/targets/` are statistical bands (volatility by default, trend, ATR), at horizons 2, 4, 8 and 16 bars. Next steps to decide: targets from the portfolio optimizer (expected returns of the chosen strategy), from mean reversion (z-score / half-life) or support and resistance (Donchian, pivots), a calibration report over many past analysis dates (the hit rate is computed per date today), and configurable horizons in the UI (the API takes `horizons`).
- [ ] **Recommendations:** signal-based scoring built on `analytics.indicators` (regimes, momentum, mean reversion) and the portfolio allocation.
- [ ] **More portfolio tools:** benchmark tracking and Black-Litterman views (skfolio `BenchmarkTracker`, `BlackLitterman` prior), transaction costs and turnover limits in the backtest, and saving a chosen allocation to compare later against the trackio runs.
- [ ] **Longer history for indicators:** the YTD load (~200 bars) leaves `sma_200`, `momentum_12_1`, `max_drawdown_252` and `vol_regime_pctile` mostly empty. Backfill with `make byma-candles ARGS="--since 2024-11-01 --full-refresh"` (up to 730 days), then `make dbt-build && make indicators`, and update README "What's loaded".
- [ ] **Endpoint discovery script** (optional, from the original plan): download the website's `main.*.js`, extract endpoints and `Options` values, and diff them against `endpoints.py`.
- [ ] **Remove the template `example` source** from `app/etl/sources` and `SOURCES` once it is no longer useful for UI experiments.
- [ ] **Convert older modules to Google-style imports:** most routers, `app/etl` and the BYMA source still use `from module import Name` (see "Imports" in `CLAUDE.md`). Convert them when they are next changed.

## Verification

- [ ] **Yahoo screener, fundamentals and earnings live:** daily candles were checked live (2026-12-06). The screener, `get_info` and `get_earnings_dates` need Yahoo's cookie and crumb (`fc.yahoo.com`, `finance.yahoo.com`), which the Claude sandbox could not reach. Check them on the first GitHub run: `instruments` should hold about 500 `most-traded` rows and `fundamentals` / `earnings` should fill.
- [ ] **Summary email with real data:** the builder was checked on 4 US tickers and with synthetic tests; earnings and fundamentals sections were never filled from live Yahoo data (see the item above). After the first full weekly run, open the Summary page, check the reading time stays under 10 minutes, tune the defaults (liquidity floor, z-score floors, profile thresholds), and send a test email (Gmail app password in `.env`) to check how Gmail renders it.
- [ ] **Yahoo units for `dividend_yield` and `debt_to_equity`:** the fundamentals profiles assume both are in percent (recent Yahoo answers); confirm on live rows and adjust the default thresholds if not.
- [ ] **First weekly workflow run:** add the secrets and variable (README "Weekly workflow"), run it by hand from the Actions tab, then `make pull-data` locally and check the Calendar page.

- [ ] **Weekday live-API workflow:** `.github/workflows/byma-live.yml` (runs `pytest -m live` Mon–Fri at 21:30 UTC) has never run because the repo has no GitHub remote. After pushing, trigger it once with `workflow_dispatch` and confirm it passes.
- [ ] **New pages in a browser:** the Calendar, Indicators, ticker (`/indicators/GGAL`) and Portfolio pages have component tests with the chart library mocked, but were never seen rendered. A headless Chromium is now available through the project Playwright MCP server (`.mcp.json`); use it with `make dev` running. Check candlesticks, volume, overlays and panes, pattern markers, the target cone, the ⓘ tooltips (hover, click, Escape), the search combobox, the equity chart and weights table, and the 390 px mobile layout.
- [ ] **trackio dashboard embed:** `make trackio` serves http://localhost:7860 (checked: HTTP 200) and runs are logged to `data/trackio`, but the iframe on the Portfolio page was not seen in a browser. If the dashboard refuses to be framed, keep only the link.
- [ ] **Project Playwright MCP server in Claude Code:** `.mcp.json` runs `playwright-mcp` from `frontend/node_modules` with Chromium stored in the project (`PLAYWRIGHT_BROWSERS_PATH=0`, downloaded by `make install`). It was tested by driving it over stdio, not yet loaded by Claude Code. Restart Claude Code, approve the `playwright` server, and confirm `browser_navigate` works. The old user-level entry in `~/.claude.json` (it expects Chrome at `/opt/google/chrome`) can be removed with `claude mcp remove playwright -s user`.
