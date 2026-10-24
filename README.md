# OpenBYMA

Track, analyze and alert on BYMA market data

**Stack:** FastAPI · SQLModel/SQLite (config) · dlt → DuckDB (data) · dbt-duckdb · Vue 3 + TypeScript + Tailwind

## Requirements
- [uv](https://docs.astral.sh/uv/) (manages Python 3.12 automatically)
- Node 20+ and [pnpm](https://pnpm.io/) 10+
- make

## Quick start
```bash
make install
make dev            # API http://localhost:8000/docs · UI http://localhost:5173
```
Open the UI, create a pipeline with the `byma_candles` source (see [BYMA market data](#byma-market-data)), then click **Run** and look at the result on the **Data** page.

## BYMA market data

Loads per-ticker OHLCV candles and market snapshots from **BYMA Open Data**
(`open.bymadata.com.ar`), the undocumented backend of BYMA's public website:
no API key, data delayed ~20 minutes. The request logic (endpoint paths, the
per-endpoint `Options` header, JSON bodies) is ported from
[carvalab/openbymadata](https://github.com/carvalab/openbymadata) (MIT).

> **Personal use only.** This uses an undocumented public website backend that
> can change without notice. For commercial use, BYMA's official licensed API
> (`apigw.byma.com.ar`, requires a Market Data contract) is the right route.

Code: `backend/app/etl/sources/byma/` (`endpoints.py` registry, `client.py`,
`transforms.py`, `source.py`). Two sources are registered:

| Source | Tables (dataset `byma`) | Write | Use |
|---|---|---|---|
| `byma_candles` | `candles`, `index_candles` | merge on `(symbol, settlement, resolution, ts_utc)` | daily OHLCV history, incremental |
| `byma_snapshots` | `quotes`, `panels` (append, with `snapshot_at`), `instruments` (merge) | | intraday volume series when run on a schedule, ticker universe |

### Running
From the UI: create a pipeline with source `byma_candles` or `byma_snapshots`,
dataset `byma`, and params such as `{"symbols": ["GGAL", "YPFD"]}`. Or from the
CLI (stop `make dev-api` first, DuckDB is single-writer). CLI runs reuse the
`byma-candles` / `byma-snapshots` pipeline rows and show up in run history:

```bash
make byma-candles ARGS="--symbols GGAL,YPFD --indices M"   # first load: last 14 days
make byma-candles                                          # incremental, keeps previous params
make byma-candles ARGS="--backfill-days 60 --full-refresh" # drop tables + state, reload
make byma-snapshots ARGS="--symbols GGAL,YPFD"             # quotes + all 4 panels
make test-live                                             # smoke-test the live API
```

`byma_candles` params: `symbols` (empty = every ticker in `panels`, default
`["leading-equity"]`), `settlement` (`24HS`; `CI`/`48HS`/`1`/`2`/`3`),
`resolutions` (`["D"]`; `W`, `M`), `backfill_days` (14) or `start_date`,
`include_indices` (e.g. `["M"]`), `lookback_days_daily` (3), `chunk_days_daily`
(365), `delay` (0.2 s between requests), `timeout` (20 s), `workers` (4
concurrent requests). Each series keeps its own incremental cursor, so a symbol
added later is backfilled on its own. Every run re-fetches the last
`lookback_days_*` so late corrections are merged.

`byma_snapshots` params: `symbols` (for `quotes`), `settlement`, `panels`
(default all: `leading-equity`, `general-equity`, `cedears`, `etf`),
`skip_untraded` (true: drops all-zero rows, which BYMA serves on non-trading days).

Column names: `last_price` (BYMA `settlementPrice`), `turnover`
(`volumeAmount`), `trades` (`numberOfOrders`), `pct_change` (`imbalance`, a
fraction: `-0.0118` = -1.18 %). Unmapped API fields are kept, snake_cased. A
schema contract freezes column types, so an API type change fails the run
instead of corrupting data.

### Example queries
```sql
-- 20-day average volume per ticker
select symbol, avg(volume) as avg_volume_20d
from (
  select symbol, volume,
         row_number() over (partition by symbol order by trade_date desc) as n
  from byma.candles where resolution = 'D'
) where n <= 20
group by symbol order by avg_volume_20d desc;

-- last 60 daily candles for GGAL
select trade_date, open, high, low, close, volume
from byma.candles
where symbol = 'GGAL' and settlement = '24HS' and resolution = 'D'
order by trade_date desc limit 60;
```

### Verified live (2026-10-24)
| Question | Finding |
|---|---|
| History depth | ~2 years (first bar 730 days back). Windows entirely older answer `no_data` or `s:"error"` with a blank `errmsg`. Start dates are clamped to 730 days. |
| Max range per request | ≥ 1100 days worked in one request for `D`. The 365-day chunk is conservative. |
| Intraday `1`/`5`/`60` | **Not served**: the endpoint returns the same daily bars as `D`. Not checked during market hours (verified on a Saturday). The source detects this and skips those bars with a warning instead of storing mislabelled data. Use `byma_snapshots` on a schedule for intraday volume. |
| Daily timestamps | 03:00 UTC = midnight Buenos Aires. `trade_date` is derived in `America/Argentina/Buenos_Aires`. `W` bars are stamped Friday, `M` bars the last trading day. |
| `from`/`to` | Both inclusive. |
| Symbol format | History needs the settlement: `"GGAL 24HS"`. A bare `"GGAL"` silently returns `no_data`, and so does `"GGAL CI"`. |
| `volume` / `turnover` | `volume` is nominal units. For `D` (MEP dollar) tickers prices and turnover are in USD (e.g. `GGALD` ≈ 3.8). `C` tickers have currency `EXT` (cable). |
| Non-trading days | Quotes and panels return every row with price and volume 0, and leave out `tradeHour`, `tickDirection` and `openInterest`. |
| Index `M` | On 2026-10-19/20 the bars are all `0.0`, and after that the level is ~28× lower (≈ 99k vs ≈ 2.85M). Looks like a rebase or a data glitch upstream; handle it in dbt. |
| Rate limiting | No 429s or blocks seen at 4 concurrent requests with a 0.2 s delay (small runs only). |

## Common tasks
```bash
make help           # all targets
make test           # pytest + vitest
make lint           # ruff + typecheck + prettier
make gen-api        # regenerate frontend API types after backend changes
make clean          # wipe local data (SQLite, DuckDB, dlt state)
```

## Project layout
```
backend/    FastAPI app, dlt sources (app/etl), tests
frontend/   Vue 3 + Vite
transform/  dbt project (staging → marts) on the same DuckDB file
data/       local state (gitignored)
.claude/    Claude Code skills + auto-format hook (see CLAUDE.md)
```

## Template updates
This project was generated with Copier. To pull in template changes: `uvx copier update`.
