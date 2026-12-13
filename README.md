# OpenBYMA

[![CI](https://github.com/fddemarco/openbyma/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/fddemarco/openbyma/actions/workflows/ci.yml)
[![Backend coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/fddemarco/openbyma/badges/coverage-backend.json)](https://github.com/fddemarco/openbyma/actions/workflows/ci.yml)
[![Frontend coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/fddemarco/openbyma/badges/coverage-frontend.json)](https://github.com/fddemarco/openbyma/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![Node 22](https://img.shields.io/badge/node-22-5FA04E?logo=nodedotjs&logoColor=white)](frontend/package.json)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![code style: prettier](https://img.shields.io/badge/code_style-prettier-ff69b4?logo=prettier&logoColor=white)](https://prettier.io)

Track, analyze and alert on BYMA (Bolsas y Mercados Argentinos) market data.

**Stack:** FastAPI · SQLModel/SQLite (config, run history) · dlt → DuckDB (market data) · dbt-duckdb · Vue 3 + TypeScript + Tailwind

**Status (2026-10-25):** loading, run warnings, the data calendar, dbt models (daily returns), 118 technical/statistical/risk indicators per ticker, the Indicators screener, TradingView-style ticker charts with buy/sell targets, ticker search and a backtested portfolio optimizer (skfolio, tracked with trackio) are done. Alerts, bookkeeping and bookmarks are not built yet. See [`TODO.md`](TODO.md).

## Requirements
- [uv](https://docs.astral.sh/uv/) (manages Python 3.12 automatically)
- Node 20+ and [pnpm](https://pnpm.io/) 10+
- make

## Quick start
```bash
make install
make dev            # admin UI http://localhost:5173 (API :8000), user UI http://localhost:5174 (API :8001)
```

OpenBYMA is two apps that share no routes or pages:

- The **admin app** (Pipelines, Runs, Calendar, Data, CEDEARs) loads and rebuilds the data and publishes the warehouse snapshot. Only the accounts or Google Groups that IAP lets into it (`ADMIN_ACCESS`) may use it.
- The **user app** (Signals, Indicators, Spreads, Summary, Portfolio, Holdings, My instruments, Alerts, Strategies, Settings) is where each person keeps their own holdings, trades, watchlist, alerts, strategies, investment policy and summary template. Nobody sees or changes anyone else's. It reads its own copy of the warehouse, restored from the snapshot when it starts.

Deployed, each app sits behind Google sign-in (IAP) with its own allow-list, and checks IAP's signed header itself. On your laptop (`AUTH_MODE=local`) you are the only user, `LOCAL_USER_EMAIL`, and the admin. Set it to the address you sign in with on Cloud Run to see the same data when both use the same `DATABASE_URL`. Data saved before the app had users goes to the local user of a local database; on a shared one (Neon), give it to your account once with `cd backend && uv run python -m scripts.users claim you@gmail.com`. Locally the admin app's **Push** publishes to `data/published`, and the user app restores from there when it starts (unless `GCS_BUCKET` or `HF_DATASET` is set): restart `make dev-user-api` to see new data.

Admin app pages:
- **Pipelines** page: the configured BYMA pipelines. Click **Run** to refresh, or edit the params (JSON).
- **Runs** page: status, rows loaded, warnings (amber `⚠ N` badge) and the full error for failed runs. Click a row to expand it.
- **Data** page: browse every DuckDB table (preview of up to 1000 rows).

User app pages:
- **Settings** (header): who you are signed in as, where your alert emails and weekly summary go (default: your sign-in address), whether you get the weekly summary, and your Telegram chat id.
- **Search** (header, every page): prefix search on the BYMA ticker (`GG` → GGAL, GGALD…); Enter opens the ticker page. Company names and CEDEAR home tickers are not loaded yet (see TODO).
- **Indicators** page: the latest bar of every ticker with its indicators, grouped in tabs (overview, trend, momentum, volatility, volume, mean reversion, regime, relative, risk, econometrics, patterns). Click the sort arrow in a header to sort; filters, tab and sort live in the URL. Every indicator name is a bold, underlined link: hover hints "Click for details", and a click opens a full-page explanation with its classification (family, kind), a plain-language definition and how to read it.
- **Ticker page** (`/indicators/GGAL`): candlesticks and volume (lightweight-charts, the open-source TradingView library), any indicator as an overlay or a pane below, candlestick-pattern markers, the latest readings, and **buy and sell targets** at 2, 4, 8 and 16 bars. Targets are drawn as a dashed cone; the method (volatility band by default, trend band, ATR band), confidence and analysis date are selectable, and for a past date the table shows whether the realized close stayed inside the interval.
- **BYMA / NYSE switch** (ticker page of a mapped CEDEAR): the CEDEAR's pesos price (**BYMA**), the US share (**NYSE**), both in dollars per US share (**Both**: the CEDEAR's `D` line x ratio next to the US close) or the **Implied CCL** over the last year. Hidden for tickers that are not CEDEARs.
- **Compare** page (`/compare?symbols=GGAL,BMA`): up to 6 BYMA tickers on the same charts, each in its own color. Tick tickers on Indicators and press **Compare**, or press **Compare with...** on a ticker page. Prices rebased to 100 on the first shared day, in pesos or in dollars (MEP of each day); any scale-free indicator (RSI, volatility, z-score, beta, ...) as one line per ticker; the latest indicators side by side (highest and lowest marked); Yahoo fundamentals side by side (best marked where the metric has a direction); return correlations as a heatmap; and a **pair** panel for two of them: price ratio with its rolling average and 2-deviation band, gap to the average, typical gap, z-score, rolling correlation and beta, relative strength over 20 and 60 days, and whole-period fits (hedge ratio, Engle-Granger cointegration p-value, residual z-score, half-life). `GET /api/compare`, `/api/compare/indicator`, `/api/compare/pair`.
- **Spreads** page: every CEDEAR priced on both markets on the latest common day (or a chosen one): implied CCL (pesos close x ratio / US close), its gap to the median implied CCL (negative = cheap in pesos), and the `D` line's gap to the US price (what you pay over the US price with MEP dollars). Filter by ticker or name and minimum pesos traded; sort by gap, turnover or `D` gap. `GET /api/cedears/spreads`.
- **CEDEARs** page (admin app): the CEDEAR -> US ticker mapping and ratios. **Sync from BYMA** adds new CEDEARs and re-estimates ratios; edit a US ticker or ratio inline (the row becomes manual), add or delete rows. Rows without a ratio, with an estimated one (`~`), or whose US ticker is outside the Yahoo universe are highlighted; "Needs attention only" lists just those.
- **My instruments** page: everything you hold, traded (Holdings trades) or watch, with the latest close, the summary's trend rule, the positive / neutral / negative indicator counts, quantity at average cost, unrealized and realized results, totals per currency and every closed trade. Costs and results are also shown in dollars: each trade (and a holding's cost) at the MEP rate of its own day, what you hold at the latest MEP, so a pesos gain that only matched the peso's fall shows as about zero. A trade entered in dollars on a pesos line is valued in pesos at the MEP of its day. The **Everything, in dollars** card adds pesos and dollar lines together. Click a row for the ticker's **Summary** tab: returns, results over time (chart, in pesos or dollars), trades and the alerts on it.
- **Alerts** page: rules on one instrument or on all of My instruments (price levels, day moves, volume spikes against the 20-session average, the close crossing its 10- to 200-day average, the 50-day crossing the 200-day, the summary's trend and strong-trend rules, distance from your cost, your target price, indicator signal counts) or on a saved strategy's live check. An alert fires once, when its rule starts to hold. **Add alert** buttons with one-click presets sit on My instruments, the Summary tab (also at the buy and sell targets), the Summary page sections and saved strategies. Fired alerts show in the app (badge in the nav) and open the weekly email. Rules with **Send** on also go out by email (the app's Gmail account, see below) and Telegram (the app's bot, `TELEGRAM_BOT_TOKEN`), to where you asked on **Settings**: on a check with **Send what fires** (`POST /api/alerts/check?send=true`), and for everyone after the loads of the weekly job and `make daily` (`uv run python -m scripts.users alerts --send`). The admin app's own runs (Run now, `DAILY_RUN_AT`) never check or send anyone's alerts.
- **Summary** page: the weekly summary email builder (see "Weekly summary email").
- **Portfolio** page: pick the universe (panels, currency, minimum average daily turnover, minimum share of days traded, liquidity lookback, maximum tickers) and see live which tickers pass and why the others don't. Then run a walk-forward backtest of up to ten skfolio strategies (equal weight, inverse volatility, minimum variance, maximum Sharpe, minimum CVaR, risk parity, maximum diversification, HRP, HERC, and max return under the risk cap), optionally under a **risk cap** (volatility, CVaR or CDaR; None, Conservative, Moderate or Aggressive presets or a custom limit; see [docs/portfolio-risk-cap.md](docs/portfolio-risk-cap.md)): growth of 1 vs the S&P Merval, metrics with a star for the best, and the allocation to hold now. Every run is logged to trackio (`make trackio` serves its dashboard on http://localhost:7860, also embeddable on the page).
- **Strategies** page: named, transparent rule sets replayed on past Yahoo prices in dollars, each with its evidence label (strong, moderate, speculative) and a detail page. Ten are predefined: buy and hold, calendar and band rebalancing, capped equal weight, a 200-day trend filter, inverse volatility, hierarchical risk parity, a 12% volatility target, a dual momentum rotation (SPY, EFA, EEM, IEF) and a blend of three of them. Duplicate one to make your own (weights, inverse volatility or HRP, momentum top N, volatility target, cap, trend filter, rebalancing, costs, or a blend of other strategies). The comparison ranks by smallest drawdown by default, since backtest risk carries over to live results far better than backtest returns. Each detail page shows a risk-first tearsheet (drawdown, worst 12 months and calendar year, time under water, Sortino, Calmar, one-way turnover: a full switch from one asset to another is 100%; costs are charged on both the sale and the purchase), the gap to the policy's benchmark (beta, tracking error, up/down capture), the **deflated Sharpe ratio** after counting every variant you have backtested, bootstrap ranges and the odds of a 10-50% fall within 10 years, the drawdown curve and monthly returns, a **robustness sweep** of any numeric rule, of two rules at once (a 5 x 5 heatmap around the chosen pair) or of the replay start year, and the **live track** (incubation) since you saved the rules (predefined strategies: since the app first checked them; an app update that changes their rules restarts it), checked against a failure rule set in advance (your drawdown or lag limit, or the 95th percentile of simulated drawdowns).
- **Calendar** page (admin app): a month view of what data exists and what the pipelines did on each market date. Use it to get context before analysing:
  - **cell shade** (blue, darker = more): how many tickers traded that day (legend under the grid). White means no trading data; gray means a weekend.
  - **top-right number:** tickers traded.
  - **▲/▼ %:** Merval day change. **⤓ break** marks a jump larger than 50% (the October rebase), shown instead of a fake return.
  - **✓ / ✕ / ⚠:** successful, failed and warning runs that day (by Buenos Aires date).
  - **summary tiles:** candle coverage of the whole dataset, plus trading days, tickers, bars and runs for the month.
  - **clicking a day** opens most traded (ARS turnover), top gainers and losers, and that day's runs with their errors and warnings.
  - The month and day are in the URL (`/calendar?month=2026-10&day=2026-10-22`), so a view can be bookmarked. The API behind it is `GET /api/calendar?start=&end=` and `GET /api/calendar/{day}`.

## What's loaded

Everything lands in the DuckDB schema `byma` in `data/warehouse.duckdb`. That file is local and gitignored; `make clean` deletes it.

| Table | Contents | Loaded so far (2026-10-24) |
|---|---|---|
| `candles` | daily OHLCV per ticker, merge on `(symbol, settlement, resolution, ts_utc)` | 18,802 bars, 101 tickers, 2026-01-02 → 2026-10-23 (YTD, `leading-equity` + `general-equity` panels, 24HS) |
| `index_candles` | daily bars of indices, key `(symbol, resolution, ts_utc)`, volume always 0 | `M` (S&P Merval), 198 bars YTD |
| `instruments` | tickers listed in the configured `panels`, all settlements (type, currency, panel), refreshed by every `byma-candles` run | 209 tickers (`leading-equity` + `general-equity`) |
| `instrument_names` | company name of each pesos-line ticker in the `panels` (`name`) and, for CEDEARs, the underlying's ticker on its home exchange (`home_symbol`, e.g. `BRK/B`) and `home_market`, from BYMA's security profile. One call per ticker the first time it is listed (several minutes on a first load with `cedears`), none afterwards; `names: false` skips it. Feeds the header search | not loaded yet |

US market data lands in the DuckDB schema `yahoo` (source `yahoo_market`, through yfinance). Yahoo's terms allow personal use only: don't publish this data.

| Table | Contents |
|---|---|
| `instruments` | the universe, replaced every run: the `top` US stocks by average daily traded value (3-month average volume x price, picked from the `screen_pool` largest companies above `min_market_cap`), the `etfs` list (`DEFAULT_ETFS`: index, sector, bond, metals and miners ETFs), the US tickers of mapped CEDEARs and extra `symbols`; `reasons` says which lists put each ticker there |
| `candles` | daily bars per `(symbol, trade_date)`: as-traded OHLC, `adj_close` (splits and dividends) and volume; first load `years` back (5), then the last `lookback_days` (5) again |
| `fundamentals` | a snapshot per `(symbol, as_of)`: sector, industry, valuation (P/E, forward P/E, P/B, P/S, EV/EBITDA, PEG), growth, margins, returns, leverage, dividends, analyst targets; refreshed when older than `snapshot_max_age_days` (6). Also read for the peso lines of BYMA's equity panels as `<symbol>.BA` (`local_fundamentals`, on by default; needs `byma.instruments`, so run `byma-candles` first); those rows are in pesos and have no Yahoo candles |
| `earnings` | past and upcoming releases per `(symbol, earnings_at)`: EPS estimate, reported EPS, surprise in percent (stocks only) |

A Yahoo run stops after `budget_minutes` (30). Tickers left over, and tickers Yahoo didn't answer for, are listed in the run's warnings and the run is marked **partial**; every ticker keeps its own cursor, so running it again continues where it stopped. BYMA runs are also marked partial when a series is skipped after server errors.

**CEDEAR mapping.** The app database maps each CEDEAR (pesos line, e.g. `AAPL`) to its US ticker and conversion ratio (CEDEARs per share). `POST /api/cedears/mapping/sync` (or `make cedears-sync` with the API stopped) adds every CEDEAR in `byma.instruments` and takes the underlying's ticker, name and exchange from BYMA's security profile (`bnown/fichatecnica/especies/general`, field `simboloMercado`: `BA.C` -> `BAC`, `BRKB` -> `BRK/B` -> `BRK-B`). The first sync looks up every CEDEAR (about 700, a few minutes); later syncs only new ones. Without a profile the CEDEAR ticker itself is the guess. BYMA publishes no ratio, so it is inferred from prices: the median of US close / cable-line (`C`) close over the last 30 common trading days, or, for CEDEARs with too few cable trades, US close / MEP-line (`D`) close corrected by the MEP-cable gap measured on the CEDEARs that trade on both (the `D` line trades several percent above par). Checked live on 2026-12-06: AAPL 20, MSFT 30, KO 5. `PUT /api/cedears/mapping/{symbol}` edits a row by hand; syncs never change manual rows.

dbt models (`make dbt-build` with the API stopped, or `curl -X POST localhost:8000/api/transform/run`) build on those tables. They fail until `byma-candles` has loaded `candles` and `index_candles`.

| Model | Contents |
|---|---|
| `staging.stg_byma__candles` (view) | `byma.candles` plus a `traded` flag (`volume > 0`) |
| `staging.stg_byma__index_candles` (view) | `byma.index_candles` without the always-zero volume |
| `marts.daily_returns` | daily bars of traded days per ticker, `turnover`, `previous_close` and `daily_return` (fraction) since the previous traded day |
| `marts.dollar_rates` | per market date, the `mep` and `ccl` dollar rates BYMA's own prices imply: the median of pesos close / dollar-line close (`D` for MEP, `C` for cable) over every instrument that traded on both lines that day (at least 3, else null), with `mep_pairs` / `ccl_pairs`. My instruments uses the MEP to show pesos prices, returns, the total held, costs and results in dollars |
| `marts.index_daily_returns` | daily index closes and returns; `is_series_break` marks moves above 50 % (the `M` rebase) and their return is null |

The `indicators` pipeline (`make indicators` with the API stopped, or **Run** on the Pipelines page) reads those marts and writes **`analytics.indicators`**: one row per ticker and traded day with 121 columns (59 tickers, 10,335 rows on 2026-10-25). It is rebuilt from scratch on every run and takes about 7 seconds.

| Family | Examples | Computed with |
|---|---|---|
| Trend | SMA/EMA, MACD, ADX/±DI, Aroon, Parabolic SAR, SuperTrend, Ichimoku, KAMA, regression slope | TA-Lib, polars |
| Momentum | RSI 14/2, Stochastic, StochRSI, Williams %R, CCI, ROC, PPO, TRIX, TSI, Ultimate, 12-1 momentum | TA-Lib, polars |
| Volatility | close-to-close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang, EWMA, ATR, Bollinger, Keltner, Donchian | TA-Lib, polars |
| Volume | OBV, A/D, CMF, MFI, relative volume, VWAP, force index, ease of movement, Amihud, average turnover | TA-Lib, polars |
| Mean reversion | z-score, distance to VWAP, autocorrelation, variance ratio, half-life, Hurst | polars |
| Regime | efficiency ratio, choppiness, volatility percentile, `trend_regime`, `vol_regime` labels | TA-Lib, polars |
| Relative | beta, correlation and relative strength vs the S&P Merval (ARS tickers only), Sharpe, Sortino, skew, kurtosis, drawdown | polars |
| Risk | VaR, CVaR, CDaR, EVaR, Ulcer index, semi-deviation, max drawdown | skfolio |
| Econometrics | GARCH(1,1) volatility and forecast, ADF / KPSS / variance-ratio p-values | arch |
| Patterns | the 61 TA-Lib candlestick patterns, summarized as bullish / bearish lists and a score | TA-Lib |
| Signal counts | `signals_positive`, `signals_neutral`, `signals_negative`: how many decorrelated indicators read the bar bullish, neutral or bearish | polars, numpy |

Windows count **traded bars** (no-trade days are left out). Indicators need history: with the YTD load (~200 bars), `sma_200`, `momentum_12_1`, `max_drawdown_252` and the volatility percentile are mostly empty; load more with `make byma-candles ARGS="--since 2024-11-01 --full-refresh"`. GARCH is fit once on each ticker's whole history (descriptive, not a backtestable forecast). The catalog (`GET /api/indicators/catalog`, `backend/app/indicators/catalog.py`) documents every column.

**Signal counts.** 36 directional indicators each get a vote, +1 / 0 / -1 (`backend/app/indicators/votes.py`), under two methods. **Standard** uses TradingView's [Technical Ratings](https://www.tradingview.com/support/solutions/43000614331-technical-ratings/) rules where TradingView rates the indicator (close above or below a moving average; RSI below 30 and rising, above 70 and falling; Stochastic %K and %D below 20 with %K above %D; MACD above or below its signal; ADX above 20 and rising with +DI above -DI; Williams %R and CCI like RSI; Ultimate oscillator above 70 or below 30; the four-condition Ichimoku rule; 10-bar momentum rising or falling), and the zones of each catalog entry for the rest. **Statistical** keeps a vote neutral unless it is significant: distances from an average and returns become z-scores against a random walk with the ticker's own volatility (`vol_cc_20`; the close sits about sigma x sqrt(n / 3) from its n-bar mean), the regression slope uses its t-statistic, zero-line oscillators (MACD, PPO, TRIX, TSI, force index, ease of movement) are scaled by their root mean square over 120 bars, and the vote needs |z| >= 1.96 (95 %, the `significance` param). Bounded oscillators and on/off states (SAR, SuperTrend, Ichimoku, regime, patterns) keep their standard rule. Columns that measure size rather than direction (volatility, risk, p-values) have no vote, and a vote still warming up is in no count. Each vote goes to the configured **horizon** nearest its lookback on a log scale (default 20, 50 and 200 bars: the moving averages traders watch, about a month, a quarter and a year, Dow's minor, intermediate and primary trends; set `horizons` in the `indicators` pipeline params, for example `[10, 50, 100, 200]`). Votes are correlated over all tickers and days and grouped by average-linkage clustering on the absolute correlation (0.6; pairs with fewer than 250 common bars count as unrelated), but only within one grain: the same horizon, family (trend, momentum, volume, mean reversion...) and reading (trend, or overbought/oversold). One member per group is counted: the one with the highest mean correlation to its group times its coverage (`decorrelation.py`). Clustering was chosen over PCA because a principal component has no reading of its own, so it can't vote without an arbitrary threshold; a representative is a real indicator you can chart. The pipeline writes `signals_positive` / `_neutral` / `_negative` on `analytics.indicators` (for the `method` param, standard by default), **`analytics.signal_counts`** (counts per bar, horizon and method) and **`analytics.signal_groups`** (every vote's grain, group, representative, correlation, coverage and rule, per method). The Signals page shows the counts per horizon and in total by default, switches method, and drills down per ticker to horizon, family, counted indicator and every look-alike; the API is `GET /api/signals`, `/api/signals/groups` and `/api/signals/{symbol}` (each with `?method=`).

Three pipelines are configured (`make seed` creates the missing ones with these params). They are rows in the app database (SQLite, or Neon with `DATABASE_URL`), editable in the UI:

| Pipeline | Source | Params |
|---|---|---|
| `byma-candles` (id 1) | `byma_candles` | `{"symbols": [], "panels": ["leading-equity", "general-equity", "cedears"], "resolutions": ["D"], "include_indices": ["M"], "start_date": "2026-01-01"}` |
| `yahoo-market` (dataset `yahoo`) | `yahoo_market` | `{"top": 500, "years": 5, "budget_minutes": 30}` (created by `make seed` or `make yahoo`) |
| `indicators` (id 2, dataset `analytics`) | `indicators` | `{"benchmark": "M"}` (created by `make indicators`) |

To add the CEDEAR panel to an existing `byma-candles` row, run `make byma-candles ARGS="--panels leading-equity,general-equity,cedears"` once (flags are saved).

`symbols: []` means every 24HS ticker listed in `panels`. 108 of those tickers have no candles because they haven't traded this year (the API answers `no_data`). They will appear once they trade.

## Daily use

The market is open on Argentine business days, about 10–17 hs Buenos Aires time (UTC-3). Data is delayed about 20 minutes.

| When | What | How |
|---|---|---|
| Once per trading day, after the close | refresh daily candles, rebuild the dbt models, then the indicators and the alert check | Automatic with `DAILY_RUN_AT=18:30` in `.env` while the API runs; **Run now** under **Daily update** on the Pipelines page; or `make daily` with the API stopped (for cron) |
| One step by hand | any of the three | **Run** `byma-candles` or `indicators` in the UI, `curl -X POST localhost:8000/api/transform/run` for dbt (or `make byma-candles`, `make dbt-build`, `make indicators` with the API stopped) |

**Daily update.** The chain runs `byma-candles`, then `dbt build`, then `indicators`, and stops at the first step that fails (a `partial` load still goes on). With `DAILY_RUN_AT` set (HH:MM, Buenos Aires), the API checks every minute and starts it once per BYMA trading day at that time, or at the first check after it if the API starts later; weekends and Argentine holidays are skipped. Its loads show up on the Runs page with trigger `schedule`, and a scheduled run already stored for the day keeps a restarted API from running it twice. `make daily` then checks everyone's alerts (`scripts.users alerts --send`); the in-app schedule doesn't, since the admin app never touches users' data. On Google Cloud the apps scale to zero, so the in-app schedule is for a local API that stays up; use `make daily` from cron, or the weekly job, there.

`byma-candles` is incremental. Each ticker keeps its own cursor, and every run re-fetches only the last 3 days, so late corrections are merged and nothing is duplicated. Running it on a weekend or holiday is harmless.

### Two ways to trigger runs (DuckDB has one writer)
DuckDB allows only **one process** to write to `data/warehouse.duckdb`. Pick the way that matches whether the API is running:

- **Admin API running** (`make dev` or `make dev-admin-api`): trigger through the API, which uses its shared connection. (The user API keeps its own copy in `data/user`, so it doesn't block either way.)
  ```bash
  curl -X POST localhost:8000/api/pipelines/1/run   # byma-candles
  ```
- **API stopped**: use the CLI. It reuses the same pipeline rows, so runs still show up on the Runs page.
  ```bash
  make byma-candles                                  # incremental, keeps the saved params
  ```
  If you run the CLI while the API is up, it fails with a DuckDB `Could not set lock on file` error. Stop the API, or use `curl`.

### Running on Google Cloud
The apps run on Google Cloud: two Cloud Run services (`openbyma`, the user app, and `openbyma-admin`), each behind a Google sign-in with its own allow-list and service account, a weekly Cloud Run job started by Cloud Scheduler, Neon Postgres (unchanged) for pipelines and runs, and a private GCS bucket for the warehouse snapshot. `infra/gcp` holds the Terraform and `.github/workflows/infra.yml` deploys it on each release, with no keys or secrets in GitHub. Setup, costs, data migration and operations: [infra/gcp/README.md](infra/gcp/README.md). Locally, set `GCS_BUCKET` in `.env` (after `gcloud auth application-default login`) to make `make pull-data` / `make push-data` and the Data sync buttons use the bucket.

### Weekly workflow and the Hugging Face snapshot (before Google Cloud)
Once the repository variable `GCP_PROJECT_ID` is set, this workflow stops running and the Cloud Run job above takes over.

`.github/workflows/weekly.yml` runs every Saturday (09:00 Buenos Aires) on GitHub: it restores the warehouse from a **private Hugging Face dataset** (Parquet per table, dlt's cursors included), creates the default pipelines if missing, runs `byma-candles`, `yahoo-market`, the CEDEAR sync, dbt and `indicators`, and publishes the snapshot again (history squashed to one commit, so it stays small). Pipelines and runs are stored in **Neon** Postgres, so the local app shows the workflow's runs (trigger `github`). Load steps may fail or be partial; whatever loaded is still published, and the job is marked failed.

Setup (all free tiers):
1. Neon: create a project and copy its connection string. Hugging Face: create a write token. The workflow creates the dataset as private on its first run and refuses to push to a public one (Yahoo's terms allow personal use only).
2. GitHub repository settings: secrets `NEON_DATABASE_URL` and `HF_TOKEN`, variable `HF_DATASET` (e.g. `your-user/openbyma-data`).
3. Local `.env`: `DATABASE_URL` (the same Neon string), `HF_DATASET`, `HF_TOKEN`, and optionally `GITHUB_DISPATCH_TOKEN` (a fine-grained token with "Actions: read and write" on this repository) to start the workflow from the app.
4. `make seed` creates the default pipelines; `make pull-data` (or **Pull latest data** on the Calendar page) replaces the local warehouse with the snapshot. Local loads replace nothing remotely until you `make push-data`; the next weekly run starts from whatever was published last.

### Weekly summary email
The **Summary** page builds the weekly email from a template you edit there: which sections, in what order, how many rows, and the criteria behind them. No language model is involved; every line comes from a rule over the loaded data. The template is stored in the app database (Neon in production), so the weekly job uses whatever you saved. The preview on the right re-renders as you edit and shows the reading time; the defaults aim at one page, about 5 minutes.

Sections (returns over 10, 50, 100 and 200 trading days by default; trend "up" means close above its 50-day average, above its 200-day):
- **Markets at a glance:** the benchmarks (SPY, QQQ, IWM, DIA, GLD, SLV, TLT, SMH) and the S&P Merval.
- **Notable movers:** liquid stocks (100M USD a day by default) ranked by the largest move for their volatility (z-score over 10 days), a volume surge, or closeness to a 250-day high or low. Movers correlated above 0.75 over 120 days are shown as one group ("moves with").
- **Correlated pairs that diverge:** pairs correlated 0.8-0.97 over the 120 days before the last 10, whose 10-day return gap is at least 2 standard deviations of their spread. Each ticker appears once.
- **Earnings:** reports of the last 7 days with the biggest surprises, and the next 14 days' reports of the most traded stocks.
- **Fundamentals:** each mover checked against its company profile (banks, growth, tech, pharma, consumer, energy, value), and liquid stocks that pass every check and trend up. Profiles, the sectors they match and their thresholds are editable on the page; the defaults are rules of thumb.
- **CEDEAR spreads:** median implied CCL and the cheapest and priciest liquid CEDEARs.
- **Strong trends (watchlist, not a buy list):** liquid stocks above a rising 200-day average and within 25% (editable) of their 250-day high, nearest to the high first.
- **Strategies compared:** every strategy replayed on your holdings, risk first (drawdown, volatility, return, gap to the benchmark), and the live track of each strategy you saved, flagged when it breaks its failure rule.

`docs/research/portfolio-practices.md` summarises the research on portfolio construction, trading and price targets, with candidate portfolio rules for this email. `docs/research/quant-python-and-championships.md` covers the quant Python community and trading competitions, and the ranked proposals behind the strategy analytics above.

Each user has their own template, holdings and strategies, so each gets their own summary. Sending: set `GMAIL_USER` and `GMAIL_APP_PASSWORD` (a Gmail app password, not the account password; the app's sender) in `.env` for **Send now**, and as GitHub secrets for the weekly workflow, which sends every user who kept "weekly summary" on in Settings their summary after publishing the snapshot (not on recovery runs), to the addresses they chose there (default: their sign-in address). From the CLI: `cd backend && uv run python -m scripts.users summary [--send] [--user you@example.com --out summary.html]`.

### Calendar and recovery runs
The **Calendar** page shows, per market date, whether each source (BYMA, NYSE through Yahoo) is complete, partial (fewer than 90 % of a typical day's tickers), missing, closed (weekend or exchange holiday, from the `holidays` package) or not yet due. Click a day, shift-click another to select a range, then **Reload BYMA here** / **Reload NYSE here** (`POST /api/pipelines/{id}/recover`, runs on this machine) or **Reload both on GitHub** (`POST /api/sync/workflow`; on Google Cloud it starts the weekly Cloud Run job). A recovery run fetches that range again and merges it; the incremental cursors don't move. From the CLI: `make byma-candles ARGS="--recover-from 2026-11-02 --recover-to 2026-11-06"` (same flags for `make yahoo`), or run the workflow by hand with `recover_from` / `recover_to`.

Bridge holidays decreed late may be missing from the holiday calendar and show as missing BYMA days; a reload that loads no candles confirms the market was closed.

### Changing what is loaded
Edit the params on the Pipelines page, or pass CLI flags. CLI flags are merged into the saved params, and anything you omit stays as it was.
```bash
make byma-candles ARGS="--symbols GGAL,YPFD"                       # specific tickers
make byma-candles ARGS='--symbols "" --panels leading-equity,cedears'  # whole panels
make byma-candles ARGS="--since 2026-01-01 --full-refresh"         # drop candle tables + cursors, reload
uv run --directory backend python -m scripts.load_byma --help      # all flags
```
A ticker added later is backfilled on its own, from `start_date` if set, otherwise `backfill_days` (default 14) back. You don't need `--full-refresh` for that. You need it when you want older history for tickers that are already loaded, because their cursors have moved on.

**`byma_candles` params:**
- `symbols`: empty means every ticker in `panels` (default `["leading-equity"]`).
- `panels`: where tickers and `instruments` come from: `leading-equity`, `general-equity`, `cedears`, `etf`.
- `settlement`: `24HS` by default; also `CI`, `48HS`, or `1`/`2`/`3`.
- `resolutions`: `["D"]` by default; `W` and `M` also work.
- `backfill_days` (14) or `start_date`, for the first load.
- `include_indices`, e.g. `["M"]`.
- `lookback_days_daily` (3) and `chunk_days_daily` (365).
- `delay` (0.2 s between requests), `timeout` (20 s), `workers` (4 concurrent requests).
- `max_history_days` (730).

### Reading the data
- **No-trade days:** a bar with `volume = 0` means the ticker didn't trade that day. BYMA sets `open/high/low = 0` and carries the previous `close` forward (about 8,400 of the loaded bars). **Filter `volume > 0`** for OHLC analysis. Bars with *everything* zero carry no information and are dropped at load time with a warning.
- **Ticker suffixes:** `D` means MEP dollar (prices and turnover in USD), `C` means cable (`currency = 'EXT'`), and `B` is another share class.
- **Units:** `volume` is nominal units (shares traded). `marts.daily_returns.turnover` is `close × volume`, an estimate of the traded amount in the instrument's currency, not BYMA's exact figure.
- **Timestamps:** `ts_utc` is the bar timestamp in UTC (daily bars are stamped 03:00 UTC, i.e. midnight in Buenos Aires). `trade_date` is the Buenos Aires date.
- **Index `M`:** BYMA served all-`0.0` bars on 2026-10-19/20 (dropped), and from 2026-10-21 the level is about 28× lower (≈ 99k vs ≈ 2.85M). Treat it as a rebase (or a glitch) when computing returns; the Calendar marks that day as a series break.

Example queries (DuckDB SQL; run them in the DuckDB CLI on `data/warehouse.duckdb` with the API stopped, or adapt them into dbt models):
```sql
-- most traded tickers: average volume and turnover over the last 20 trading days
select symbol, round(avg(volume)) as avg_volume_20d,
       round(avg(close * volume) / 1e6, 1) as avg_turnover_m_ars
from (
  select *, row_number() over (partition by symbol order by trade_date desc) as n
  from byma.candles where resolution = 'D' and settlement = '24HS' and volume > 0
) where n <= 20
group by symbol order by avg_turnover_m_ars desc limit 20;

-- last 60 daily candles for GGAL
select trade_date, open, high, low, close, volume
from byma.candles
where symbol = 'GGAL' and settlement = '24HS' and resolution = 'D' and volume > 0
order by trade_date desc limit 60;

-- YTD return of the Merval leaders
select c.symbol,
       round(100 * (arg_max(close, trade_date) / arg_min(close, trade_date) - 1), 1) as ytd_pct
from byma.candles c
join byma.instruments i using (symbol, settlement)
where i.panel = 'leading-equity' and c.volume > 0
group by c.symbol order by ytd_pct desc;
```

### Logs and warnings
- **Logs** go to the console and to `data/logs/app.log` (rotated at 5 MB, 3 backups). Set `LOG_LEVEL=DEBUG` in `.env` to log every BYMA request and its date range.
- **Run warnings:** every WARNING logged by the app or the ETL during a run is stored on that run and shown on the Runs page. The CLI prints them too. Repeated messages are collapsed (`(x3)`) and the list is capped at 100.
- Runs are executed one at a time (DuckDB has a single writer). A run queued behind another stays `pending` until it starts.

Warnings you will see:

| Warning | Meaning | What was done |
|---|---|---|
| `BYMA returned no rows for panel X` | An empty panel answer: the API changed, or it is having trouble. | No tickers or `instruments` from that panel this run. |
| `GGAL 24HS D: dropped N all-zero bar(s) (no prices, no volume) on …` | BYMA served a bar with no information at all (e.g. index `M` on 2026-10-19/20). | Bars dropped. No-trade bars with the close carried forward are kept. Each series remembers its newest dropped bar, so later runs neither re-fetch from before it nor warn about it again. |
| `… N bar(s) with data dated on a weekend (kept, unexpected)` | It has never been seen; it would mean the API changed. | Kept. |
| `… BYMA served daily bars for an intraday resolution; skipped` | See the intraday note below. | Skipped. |
| `GGAL 24HS D: BYMA answered HTTP 503 after retries; series skipped until the next run` | A transient upstream error (5xx or 429) on one series. Seen once live during a full load. | That series stops for this run; its cursor is intact, so the next run catches up. Other series load normally. A 4xx still fails the run. |

### Troubleshooting
| Symptom | Fix |
|---|---|
| CLI: `Could not set lock on file ... warehouse.duckdb` | The API is running. Stop it, or trigger with `curl` (see above). |
| Run failed with `HTTP 400` | BYMA rejected the request. Check the `Options` header for that endpoint in `backend/app/etl/sources/byma/endpoints.py`, then run `make test-live`. |
| Run failed with a schema contract / data type error | A BYMA field changed type. Look at the column in the error and update `transforms.py` (coercion) or the column hints in `source.py`. |
| `make test-live` fails | The undocumented API changed. The failing test names the endpoint and the missing fields. |
| Start over | `make clean` (deletes SQLite, DuckDB and dlt state), then `make byma-candles ARGS='--symbols "" --panels leading-equity,general-equity --since 2026-01-01 --indices M'` (about 1 minute). |

## About the data source

The data comes from **BYMA Open Data** (`open.bymadata.com.ar`), the undocumented backend of BYMA's public website. There is no API key, and data is delayed about 20 minutes. The request logic (endpoint paths, the per-endpoint `Options` header, JSON bodies) is ported from [carvalab/openbymadata](https://github.com/carvalab/openbymadata) (MIT). It is also the reference for querying endpoints we don't use yet; `backend/CLAUDE.md` ("Reference for querying the BYMA API") says where to look in it and how to fall back to the website's JavaScript.

> **Personal use only.** This uses an undocumented public website backend that can change without notice. For commercial use, BYMA's official licensed API (`apigw.byma.com.ar`, requires a Market Data contract) is the right route.

Code is in `backend/app/etl/sources/byma/`:

| File | Contents |
|---|---|
| `endpoints.py` | Endpoint registry: path, method, `Options` header, body. A new endpoint is one constant. |
| `settlement.py` | `Settlement` (CI / 24HS / 48HS and their API codes) and `Ticker`. |
| `models.py` | Pydantic models for payloads and rows: candles, quote/panel rows, instruments. |
| `client.py` | `BymaApi` protocol and the HTTP client: retries, politeness delay, concurrency cap, TLS on. |
| `source.py` | `CandleSeriesLoader` and the `byma_candles` dlt source (candles, index candles, instruments). |

Market dates (Buenos Aires clock, weekends) live in `backend/app/market/`. `backend/scripts/load_byma.py` is the typer CLI. A schema contract freezes column types, so an API type change fails the run instead of corrupting data. `make test-live` (also run by `.github/workflows/byma-live.yml` on weekdays) calls every endpoint once.

### Verified live (2026-10-24)
| Question | Finding |
|---|---|
| History depth | ~2 years (first bar 730 days back). Windows entirely older answer `no_data` or `s:"error"` with a blank `errmsg`. Start dates are clamped to 730 days. |
| Max range per request | ≥ 1100 days worked in one request for `D`. The 365-day chunk is conservative. |
| Intraday `1`/`5`/`60` | **Not served** outside market hours: the endpoint returns the same daily bars as `D` (checked on a Saturday). The source detects this and skips those bars with a warning instead of storing mislabelled data. Not needed: the project uses daily bars only. |
| Daily timestamps | 03:00 UTC = midnight Buenos Aires. `W` bars are stamped Friday, `M` bars the last trading day of the month. |
| `from`/`to` | Both inclusive. |
| Other history endpoints | `bnown/seriesHistoricas/especies` (POST, `Options: technical-details`, body `{symbol, maturity: "2", fromDate, toDate, homogeneous: "1", period: "1"}`, dates `YYYY-MM-DD`) returns the same daily open, high, low, close and nominal volume as `chart/historical-series/history`. No endpoint serves bid/ask, trades or turnover for past dates: those exist only in the live quote and panel endpoints, which are not loaded. `bnown/seriesHistoricas/export` (the Excel download) answered 503. |
| Symbol format | History needs the settlement: `"GGAL 24HS"`. A bare `"GGAL"` silently returns `no_data`, and so does `"GGAL CI"`. |
| `volume` / `turnover` | `volume` is nominal units. For `D` tickers prices and turnover are in USD (e.g. `GGALD` ≈ 3.8). `C` tickers have currency `EXT`. |
| No-trade days in history | `open/high/low = 0`, `volume = 0`, `close` carried forward. |
| Rate limiting | No 429s seen. A YTD load of ~100 tickers (about 210 requests, 4 concurrent, 0.2 s apart) takes under a minute; one later full run hit a transient HTTP 503 on a single series, which is now skipped with a warning. |

## Open items
Bugs, missing features and verification tasks are tracked in [`TODO.md`](TODO.md). In Claude Code, run `/finish-session` at the end of a session to update it.

## Development
```bash
make help           # all targets
make test           # pytest (parallel) + vitest (offline; BYMA HTTP is mocked)
make test-live      # BYMA live API smoke test (network)
make coverage       # both test suites with coverage reports (backend/coverage.xml, frontend/coverage/)
make lint           # ruff, pyrefly, vue-tsc, prettier
make precommit      # every pre-commit hook on all files
make gen-api        # regenerate frontend API types after backend changes
make indicators     # rebuild analytics.indicators (API stopped; after dbt-build)
make trackio        # serve the trackio dashboard of portfolio experiments (:7860)
make clean          # wipe local data (SQLite, DuckDB, dlt state, trackio runs)
```

**Browser automation.** `@playwright/test` and `@playwright/mcp` are frontend dev dependencies. `make install` downloads Chromium into `frontend/node_modules` (`PLAYWRIGHT_BROWSERS_PATH=0`), so nothing is installed system-wide, and `.mcp.json` gives Claude Code a headless Playwright MCP server that uses it. `frontend/pnpm-workspace.yaml` overrides `@playwright/mcp`'s pinned alpha to the same `playwright` release so both share one browser; keep the versions in step when upgrading.

**Mandatory checks.** `make install` installs git hooks (`.pre-commit-config.yaml`): ruff, ruff format, **pyrefly** (strict) and the frontend typecheck run on every commit; the test suites run on push. All Python is fully type-annotated, and checker suppressions (`# type: ignore`, `# noqa`, ...) are not used: untyped dependencies get stubs in `backend/typings/`.

**Continuous integration.** `.github/workflows/ci.yml` runs on every pull request and push to `main`: ruff (lint and format), pyrefly and pytest with coverage for the backend; prettier, vue-tsc, vitest with coverage and a production build for the frontend; and a check that `frontend/src/lib/api/schema.d.ts` matches `make gen-api`. Only one run of each check workflow goes at a time across the repository: a new run, on any pull request or on `main`, cancels the one in progress. Each run's summary shows the coverage totals, and the reports are kept as artifacts for 14 days. On `main` the totals are written to the `badges` branch, which the coverage badges above read.

**Conventions.** The rules for new code (types, Protocol-based dependency inversion, package interfaces, pydantic over dicts, pendulum for dates, portable SQL through the warehouse layer, polars over pandas, typer for CLIs, naming and comments) are in `CLAUDE.md` under "Engineering conventions". `backend/CLAUDE.md` and `frontend/CLAUDE.md` cover each side; Claude Code skills live in `.claude/skills/`.

### Project layout
```
backend/    FastAPI apps (app/admin_api, app/user_api; shared: market, warehouse, etl, identity, users),
            CLI (scripts/), stubs (typings/), tests
frontend/   Vue 3 + Vite: src/admin and src/user, two builds; src/components and src/lib shared
transform/  dbt project on the same DuckDB file (staging views + marts over byma.*)
data/       local state: app.sqlite, warehouse.duckdb, dlt/, trackio/, user/ (the user app's warehouse
            copy), published/ (the local snapshot) (gitignored)
.github/    CI for pull requests, weekday live-API smoke test, weekly data load, GCP deploy
.claude/    Claude Code skills + auto-format hook
```

### Template updates
This project was generated with Copier. To pull in template changes: `uvx copier update`.
