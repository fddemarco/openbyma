# OpenBYMA

Track, analyze and alert on BYMA (Bolsas y Mercados Argentinos) market data.

**Stack:** FastAPI · SQLModel/SQLite (config, run history) · dlt → DuckDB (market data) · dbt-duckdb · Vue 3 + TypeScript + Tailwind

**Status (2026-10-24):** loading, run warnings, the data calendar and the first dbt models (daily returns) are done. Further analytics, alerts, recommendations and charts are not built yet. See [`TODO.md`](TODO.md).

## Requirements
- [uv](https://docs.astral.sh/uv/) (manages Python 3.12 automatically)
- Node 20+ and [pnpm](https://pnpm.io/) 10+
- make

## Quick start
```bash
make install
make dev            # API http://localhost:8000/docs · UI http://localhost:5173
```
- **Pipelines** page: the configured BYMA pipelines. Click **Run** to refresh, or edit the params (JSON).
- **Runs** page: status, rows loaded, warnings (amber `⚠ N` badge) and the full error for failed runs. Click a row to expand it.
- **Data** page: browse every DuckDB table (preview of up to 1000 rows).
- **Calendar** page: a month view of what data exists and what the pipelines did on each market date. Use it to get context before analysing:
  - **cell shade** (blue, darker = more): how many tickers traded that day (legend under the grid). White means no trading data; gray means a weekend.
  - **top-right number:** tickers traded.
  - **▲/▼ %:** Merval day change. **⤓ break** marks a jump larger than 50% (the October rebase), shown instead of a fake return.
  - **✓ / ✕ / ⚠ / ◷:** successful, failed and warning runs, and snapshots taken that day (by Buenos Aires date).
  - **summary tiles:** candle coverage of the whole dataset, plus trading days, tickers, bars, snapshots and runs for the month.
  - **clicking a day** opens most traded (ARS turnover), top gainers and losers, and that day's runs with their errors and warnings.
  - The month and day are in the URL (`/calendar?month=2026-10&day=2026-10-22`), so a view can be bookmarked. The API behind it is `GET /api/calendar?start=&end=` and `GET /api/calendar/{day}`.

## What's loaded

Everything lands in the DuckDB schema `byma` in `data/warehouse.duckdb`. That file is local and gitignored; `make clean` deletes it.

| Table | Contents | Loaded so far (2026-10-24) |
|---|---|---|
| `candles` | daily OHLCV per ticker, merge on `(symbol, settlement, resolution, ts_utc)` | 18,802 bars, 101 tickers, 2026-01-02 → 2026-10-23 (YTD, `leading-equity` + `general-equity` panels, 24HS) |
| `index_candles` | daily bars of indices, key `(symbol, resolution, ts_utc)`, volume always 0 | `M` (S&P Merval), 198 bars YTD |
| `instruments` | ticker universe seen in the panels (type, currency, panel) | 1,843 tickers |
| `quotes` | point-in-time quote per configured symbol (append, `snapshot_at`) | empty until the first trading-hours run |
| `panels` | point-in-time rows of the four panels (append, `snapshot_at`) | empty until the first trading-hours run |

dbt models (`make dbt-build` with the API stopped, or `curl -X POST localhost:8000/api/transform/run`) build on those tables. They fail until `byma-candles` has loaded `candles` and `index_candles`.

| Model | Contents |
|---|---|
| `staging.stg_byma__candles` (view) | `byma.candles` plus a `traded` flag (`volume > 0`) |
| `staging.stg_byma__index_candles` (view) | `byma.index_candles` without the always-zero volume |
| `marts.daily_returns` | daily bars of traded days per ticker, `turnover`, `previous_close` and `daily_return` (fraction) since the previous traded day |
| `marts.index_daily_returns` | daily index closes and returns; `is_series_break` marks moves above 50 % (the `M` rebase) and their return is null |

Two pipelines are configured. They are SQLite rows, editable in the UI:

| Pipeline | Source | Params |
|---|---|---|
| `byma-candles` (id 1) | `byma_candles` | `{"symbols": [], "panels": ["leading-equity", "general-equity"], "resolutions": ["D"], "include_indices": ["M"], "start_date": "2026-01-01"}` |
| `byma-snapshots` (id 2) | `byma_snapshots` | `{"symbols": ["GGAL", "YPFD", "PAMP", "BMA", "TXAR"]}` |

`symbols: []` means every 24HS ticker listed in `panels`. 108 of those tickers have no candles because they haven't traded this year (the API answers `no_data`). They will appear once they trade.

## Daily use

The market is open on Argentine business days, about 10–17 hs Buenos Aires time (UTC-3). Data is delayed about 20 minutes.

| When | What | How |
|---|---|---|
| Once per trading day, after the close | refresh daily candles | **Run** `byma-candles` in the UI, or `make byma-candles` |
| Every N minutes during market hours (optional) | intraday volume and price snapshots | **Run** `byma-snapshots`, or `make byma-snapshots` |

`byma-candles` is incremental. Each ticker keeps its own cursor, and every run re-fetches only the last 3 days, so late corrections are merged and nothing is duplicated. Running it on a weekend or holiday is harmless.

`byma-snapshots` appends one row per ticker per run. Before each run it asks BYMA whether the market is open; when it is closed, `quotes` and `panels` are skipped (with a warning) and only `instruments` is refreshed. Otherwise every run after 17 hs would append another copy of the closing snapshot, since BYMA keeps the day's final values. Set `"skip_when_closed": false` in the params to snapshot anyway. All-zero rows (non-trading days) are skipped too.

### Two ways to trigger runs (DuckDB has one writer)
DuckDB allows only **one process** to write to `data/warehouse.duckdb`. Pick the way that matches whether the API is running:

- **API running** (`make dev` or `make dev-api`): trigger through the API, which uses its shared connection.
  ```bash
  curl -X POST localhost:8000/api/pipelines/1/run   # byma-candles
  curl -X POST localhost:8000/api/pipelines/2/run   # byma-snapshots
  ```
- **API stopped**: use the CLI. It reuses the same pipeline rows, so runs still show up on the Runs page.
  ```bash
  make byma-candles                                  # incremental, keeps the saved params
  make byma-snapshots
  ```
  If you run the CLI while the API is up, it fails with a DuckDB `Could not set lock on file` error. Stop the API, or use `curl`.

### Scheduling
The app has no scheduler yet. With the API running all the time, a crontab like this works (cron uses the machine's timezone; these times assume Buenos Aires):
```cron
# candles after the close, Mon–Fri
30 18 * * 1-5  curl -s -X POST localhost:8000/api/pipelines/1/run
# snapshots every 15 min during the session, Mon–Fri
*/15 10-16 * * 1-5  curl -s -X POST localhost:8000/api/pipelines/2/run
```
Holidays just produce no new data.

### Changing what is loaded
Edit the params on the Pipelines page, or pass CLI flags. CLI flags are merged into the saved params, and anything you omit stays as it was.
```bash
make byma-candles ARGS="--symbols GGAL,YPFD"                       # specific tickers
make byma-candles ARGS='--symbols "" --panels leading-equity,cedears'  # whole panels
make byma-candles ARGS="--since 2026-01-01 --full-refresh"         # drop candle tables + cursors, reload
make byma-snapshots ARGS="--symbols GGAL,YPFD,ALUA"
uv run --directory backend python -m scripts.load_byma --help      # all flags
```
A ticker added later is backfilled on its own, from `start_date` if set, otherwise `backfill_days` (default 14) back. You don't need `--full-refresh` for that. You need it when you want older history for tickers that are already loaded, because their cursors have moved on.

**`byma_candles` params:**
- `symbols`: empty means every ticker in `panels` (default `["leading-equity"]`).
- `settlement`: `24HS` by default; also `CI`, `48HS`, or `1`/`2`/`3`.
- `resolutions`: `["D"]` by default; `W` and `M` also work.
- `backfill_days` (14) or `start_date`, for the first load.
- `include_indices`, e.g. `["M"]`.
- `lookback_days_daily` (3) and `chunk_days_daily` (365).
- `delay` (0.2 s between requests), `timeout` (20 s), `workers` (4 concurrent requests).
- `max_history_days` (730).

**`byma_snapshots` params:**
- `symbols`: the tickers for `quotes`.
- `settlement`.
- `panels`: all four by default (`leading-equity`, `general-equity`, `cedears`, `etf`).
- `skip_untraded`: true by default.
- `skip_when_closed`: true by default; skips `quotes`/`panels` when BYMA reports the market closed.

### Reading the data
- **No-trade days:** a bar with `volume = 0` means the ticker didn't trade that day. BYMA sets `open/high/low = 0` and carries the previous `close` forward (about 8,400 of the loaded bars). **Filter `volume > 0`** for OHLC analysis. Bars with *everything* zero carry no information and are dropped at load time with a warning.
- **Ticker suffixes:** `D` means MEP dollar (prices and turnover in USD), `C` means cable (`currency = 'EXT'`), and `B` is another share class.
- **Units:** `volume` is nominal units. In `quotes`/`panels`, `turnover` is the traded amount in the instrument's currency, and `pct_change` is a fraction (`-0.0118` = -1.18 %).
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
| `BYMA reports the market closed at …; quotes and panels skipped, instruments refreshed` | The snapshot ran outside market hours. | Nothing appended to `panels`/`quotes`; `instruments` still refreshed. |
| `panel X: all N row(s) are zero (Saturday …: weekend, the market is closed)` | The snapshot ran while the market was closed. On a weekday the message says holiday, or the session hasn't started. | Nothing appended to `panels`/`quotes`; `instruments` still refreshed. |
| `quote GGAL 24HS: all 1 row(s) are zero (…)` | Same, for a configured quote. | Not appended. |
| `BYMA returned no rows for panel X` / `quote XYZ` | An empty answer: an unknown symbol, or the API changed. | Nothing loaded. |
| `GGAL 24HS D: dropped N all-zero bar(s) (no prices, no volume) on …` | BYMA served a bar with no information at all (e.g. index `M` on 2026-10-19/20). | Bars dropped. No-trade bars with the close carried forward are kept. Each series remembers its newest dropped bar, so later runs neither re-fetch from before it nor warn about it again. |
| `… N bar(s) with data dated on a weekend (kept, unexpected)` | It has never been seen; it would mean the API changed. | Kept. |
| `… BYMA served daily bars for an intraday resolution; skipped` | See the intraday note below. | Skipped. |
| `GGAL 24HS D: BYMA answered HTTP 503 after retries; series skipped until the next run` | A transient upstream error (5xx or 429) on one series. Seen once live during a full load. | That series stops for this run; its cursor is intact, so the next run catches up. Other series load normally. A 4xx still fails the run. |

Partially untraded panels are normal (illiquid tickers) and are only logged at DEBUG.

### Troubleshooting
| Symptom | Fix |
|---|---|
| CLI: `Could not set lock on file ... warehouse.duckdb` | The API is running. Stop it, or trigger with `curl` (see above). |
| Run failed with `HTTP 400` | BYMA rejected the request. Check the `Options` header for that endpoint in `backend/app/etl/sources/byma/endpoints.py`, then run `make test-live`. |
| Run failed with a schema contract / data type error | A BYMA field changed type. Look at the column in the error and update `transforms.py` (coercion) or the column hints in `source.py`. |
| `make test-live` fails | The undocumented API changed. The failing test names the endpoint and the missing fields. |
| Start over | `make clean` (deletes SQLite, DuckDB and dlt state), then `make byma-candles ARGS='--symbols "" --panels leading-equity,general-equity --since 2026-01-01 --indices M'` (about 1 minute). |

## About the data source

The data comes from **BYMA Open Data** (`open.bymadata.com.ar`), the undocumented backend of BYMA's public website. There is no API key, and data is delayed about 20 minutes. The request logic (endpoint paths, the per-endpoint `Options` header, JSON bodies) is ported from [carvalab/openbymadata](https://github.com/carvalab/openbymadata) (MIT).

> **Personal use only.** This uses an undocumented public website backend that can change without notice. For commercial use, BYMA's official licensed API (`apigw.byma.com.ar`, requires a Market Data contract) is the right route.

Code is in `backend/app/etl/sources/byma/`:

| File | Contents |
|---|---|
| `endpoints.py` | Endpoint registry: path, method, `Options` header, body. A new endpoint is one constant. |
| `settlement.py` | `Settlement` (CI / 24HS / 48HS and their API codes) and `Ticker`. |
| `models.py` | Pydantic models for payloads and rows: candles, quote/panel rows, instruments. |
| `client.py` | `BymaApi` protocol and the HTTP client: retries, politeness delay, concurrency cap, TLS on. |
| `source.py` | `CandleSeriesLoader`, `SnapshotReader` and the two dlt sources. |

Market dates (Buenos Aires clock, weekends) live in `backend/app/market/`. `backend/scripts/load_byma.py` is the typer CLI. A schema contract freezes column types, so an API type change fails the run instead of corrupting data. `make test-live` (also run by `.github/workflows/byma-live.yml` on weekdays) calls every endpoint once.

### Verified live (2026-10-24)
| Question | Finding |
|---|---|
| History depth | ~2 years (first bar 730 days back). Windows entirely older answer `no_data` or `s:"error"` with a blank `errmsg`. Start dates are clamped to 730 days. |
| Max range per request | ≥ 1100 days worked in one request for `D`. The 365-day chunk is conservative. |
| Intraday `1`/`5`/`60` | **Not served** outside market hours: the endpoint returns the same daily bars as `D` (checked on a Saturday). The source detects this and skips those bars with a warning instead of storing mislabelled data. Still to recheck during a session. Use `byma-snapshots` for intraday volume. |
| Daily timestamps | 03:00 UTC = midnight Buenos Aires. `W` bars are stamped Friday, `M` bars the last trading day of the month. |
| `from`/`to` | Both inclusive. |
| Symbol format | History needs the settlement: `"GGAL 24HS"`. A bare `"GGAL"` silently returns `no_data`, and so does `"GGAL CI"`. |
| `volume` / `turnover` | `volume` is nominal units. For `D` tickers prices and turnover are in USD (e.g. `GGALD` ≈ 3.8). `C` tickers have currency `EXT`. |
| No-trade days in history | `open/high/low = 0`, `volume = 0`, `close` carried forward. |
| Non-trading days in snapshots | Every row has price and volume 0, and `tradeHour`, `tickDirection` and `openInterest` are missing. |
| Rate limiting | No 429s seen. A YTD load of ~100 tickers (about 210 requests, 4 concurrent, 0.2 s apart) takes under a minute; one later full run hit a transient HTTP 503 on a single series, which is now skipped with a warning. |

## Open items
Bugs, missing features and verification tasks are tracked in [`TODO.md`](TODO.md). In Claude Code, run `/finish-session` at the end of a session to update it.

## Development
```bash
make help           # all targets
make test           # pytest + vitest (offline; BYMA HTTP is mocked)
make test-live      # BYMA live API smoke test (network)
make lint           # ruff, ty, pyrefly, vue-tsc, prettier
make precommit      # every pre-commit hook on all files
make gen-api        # regenerate frontend API types after backend changes
make clean          # wipe local data (SQLite, DuckDB, dlt state)
```

**Mandatory checks.** `make install` installs git hooks (`.pre-commit-config.yaml`): ruff, ruff format, **ty** and **pyrefly** (strict) and the frontend typecheck run on every commit; the test suites run on push. All Python is fully type-annotated, and checker suppressions (`# type: ignore`, `# noqa`, ...) are not used: untyped dependencies get stubs in `backend/typings/`.

**Conventions.** The rules for new code (types, Protocol-based dependency inversion, package interfaces, pydantic over dicts, pendulum for dates, portable SQL through the warehouse layer, polars over pandas, typer for CLIs, naming and comments) are in `CLAUDE.md` under "Engineering conventions". `backend/CLAUDE.md` and `frontend/CLAUDE.md` cover each side; Claude Code skills live in `.claude/skills/`.

### Project layout
```
backend/    FastAPI app (app/: market, warehouse, etl, routers), CLI (scripts/), stubs (typings/), tests
frontend/   Vue 3 + Vite
transform/  dbt project on the same DuckDB file (staging views + marts over byma.*)
data/       local state: app.sqlite, warehouse.duckdb, dlt/ (gitignored)
.github/    weekday live-API smoke test
.claude/    Claude Code skills + auto-format hook
```

### Template updates
This project was generated with Copier. To pull in template changes: `uvx copier update`.
