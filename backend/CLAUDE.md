# Backend (FastAPI)

```
app/
  admin_api/       the admin app: launch.py (one load at a time; in the run job or in-process), create_app(), api_router() (every route behind access.require_admin: a
                   verified caller; the admin role is IAP's IAM binding), main.py (`uvicorn app.admin_api.main:app`), routers/ (pipelines, runs,
                   data, calendar, transform, sync, schedule, cedears mapping). Never imports user data.
  user_api/        the user app: create_app(), api_router() (every route behind access.current_user),
                   main.py (`uvicorn app.user_api.main:app`), routers/ (me, holdings, instruments, alerts,
                   strategies, summary, signals, indicators, search, spreads, portfolio). At start: gives a
                   local SQLite file's rows saved before users to LOCAL_USER_EMAIL, restores its warehouse copy (RESTORE_ON_STARTUP)
  web/             shared by both apps: new_app() (CORS + unauthenticated /api/health), finish()
                   (mount the API and the built UI)
  identity/        who is calling: Authenticator protocol, IapAuthenticator (verifies IAP's ES256 JWT:
                   audience, issuer, expiry; GooglePublicKeys caches the keys for an hour),
                   LocalAuthenticator (AUTH_MODE=local, refused on Cloud Run), current_identity dependency
  users/           User rows (one per Google account, first subject kept) and their settings (Telegram
                   chat, email recipients, weekly summary on/off); recipients(); claim_legacy_rows()
  config.py        Settings (env / ../.env): DATA_DIR, WAREHOUSE_DIR, CORS_ORIGINS, LOG_LEVEL, AUTH_MODE,
                   IAP_AUDIENCE, LOCAL_USER_EMAIL, SNAPSHOT_FOLDER
  config.py        also DATABASE_URL (Neon), GCS_BUCKET / WEEKLY_JOB / RUN_JOB / RUN_TIMEOUT_MINUTES, HF_DATASET / HF_TOKEN,
                   GITHUB_DISPATCH_TOKEN, STATIC_DIR (built UI served at /), RESTORE_ON_STARTUP
  db.py            app DB engine (SQLite, or Postgres/Neon from DATABASE_URL), get_session, init_db
                   (adds new nullable/defaulted columns and indexes), seed_pipelines (DEFAULT_PIPELINES),
                   owned() (a row by id, only if it is the user's), claim_unowned()
  models.py        SQLModel tables + Create/Update/Read schemas, HasId / Owned protocols, require_id,
                   OWNED_TABLES (tables with user_id: each user's data)
  logs.py          configure_logging() (stderr + DATA_DIR/logs/app.log), capture_warnings()
  market/          MarketClock protocol, MarketCalendar (pendulum, injectable clock), BYMA, date helpers
  warehouse/       Warehouse / SQLEngine protocols, SQLWarehouse (portable SQL via sqlglot),
                   DuckDBEngine + the one shared DuckDB connection (also dlt's destination)
  indicators/      technical, statistical and risk indicators (TA-Lib, arch, skfolio, polars)
    models.py        IndicatorBar (row of analytics.indicators), IndicatorInfo, Family, Pane, regimes
    catalog.py       CATALOG: label, family, chart pane, params and reading of every column
    arrays.py        numpy <-> polars glue (Prices, column(): NaN -> null), TRADING_DAYS
    trend.py … patterns.py  one module per family: frame of one ticker in, columns added
    engine.py        compute(): runs the families per ticker (order matters), final schema
    builder.py       IndicatorBuilder: reads marts.daily_returns + the benchmark via Warehouse
    votes.py         RULES: a +1/0/-1 vote per directional indicator, standard (TradingView) and
                     statistical (significance) methods
    decorrelation.py SignalSettings (horizons, method, significance), select(): groups correlated votes
                     within horizon x family x reading, one representative each (analytics.signal_groups);
                     count() (signals_* columns, added by compute()), horizon_counts() (analytics.signal_counts)
  targets/         buy/sell targets per horizon: TargetMethod protocol + volatility / trend / ATR bands,
                   plan() (realized closes for past dates)
  portfolio/       universe filter (liquidity, panel, currency), skfolio strategies, walk-forward
                   PortfolioOptimizer, ExperimentTracker protocol (TrackioTracker, NullTracker),
                   risk.py: RiskCap measures (volatility, CVaR, CDaR), presets, references, score()
  cedears/         CEDEAR -> US ticker mapping (table CedearMapping): CedearMapper.sync takes the
                   US ticker from BYMA's security profile and infers ratios from C/D-line prices;
                   manual rows are never overwritten
  compare/         tickers side by side (/api/compare): CompareBuilder (closes in pesos or MEP dollars,
                   rebased lines, latest indicators, return correlations, one indicator per ticker for
                   COMPARABLE_COLUMNS: no overlays, labels or price/volume units), FundamentalsReader
                   (Yahoo snapshot of a CEDEAR's US share or <symbol>.BA), pair.analyse (ratio bands,
                   z-score, rolling correlation and beta, hedge ratio, Engle-Granger, half-life)
  summary/         weekly summary email: Template (sections, Criteria, fundamentals Profiles; JSON in
                   SummaryTemplateRow via TemplateStore), SummaryBuilder (SQL + numpy over yahoo.*,
                   no LLM), render() (Jinja2 templates in summary/templates), GmailMailer (Mailer protocol)
  holdings/        the user's portfolio: Holding / Trade tables, Policy (target mix, band, caps, review
                   months; JSON in PortfolioPolicyRow via PolicyStore), PortfolioReviewer (drift,
                   caps, USD / CCL split, benchmark, target reviews, dividend drag, turnover,
                   disposition), RULES (the 12 named rules shown on /rules)
  strategies/      named strategies: InvestmentStrategy (parameters only), 10 predefined in catalog.py,
                   custom ones in StrategyRow, describe() (rules in words), Backtester (replays on
                   Yahoo prices; status no_result with a reason instead of errors), weights.py (target
                   at a decision date: momentum, weighting, cap, trend, volatility target), stats.py
                   (risk-first metrics, benchmark, bootstrap, deflated Sharpe), Replayer (blends,
                   benchmark, trials), TrialStore (StrategyTrialRow: rule fingerprints tried),
                   IncubationStore + Incubator (live track from the save day), sweep.py (1-D and 2-D grids, start years)
  alerts/          alert rules on My instruments and saved strategies: AlertEvaluator, AlertStore,
                   run_checks() (one user), check_everyone() (every user, after loads);
                   channels.py: Notifier protocol (EmailNotifier, TelegramNotifier), Channels / Outbox
                   (the app's Gmail account and bot, sending to each user's own destinations)
  storage/         warehouse snapshot: Snapshot (export/import Parquet via app.warehouse, under
                   etl.exclusive()), DatasetHub protocol + GcsHub (gcp.py) / HuggingFaceHub,
                   WorkflowDispatcher: CloudRunJob (gcp.py) / GitHubActions (weekly.yml);
                   RunJob (jobs.py): loads as executions of the run job, active executions of both jobs;
                   Google calls use REST (httpx) + a TokenSource (Application Default Credentials)
  schedule/        DailyChain (byma-candles -> dbt build -> indicators, stops at the first
                   failure) and DailyScheduler (thread in the API: DAILY_RUN_AT on BYMA trading days; ran_on
                   reads scheduled runs so restarts don't repeat a day); `load_byma daily` for cron
  transform/       build(): `dbt build` in-process, one at a time (AlreadyRunning)
  etl/             SOURCES registry, create_run / execute_run (serialized, captures warnings, `after`
                   callback; no DB session held open during the load), active_runs, expire_stale_runs (runs
                   unfinished past RUN_TIMEOUT_MINUTES + grace -> failed), cloud_logs (a run's Logs Explorer link)
    sources/       dlt source factories
      byma/        BYMA Open Data
        endpoints.py   Endpoint registry: path, method, Options header, default body
        settlement.py  Settlement (StrEnum: label <-> code), Ticker
        models.py      Candle, CandleBatch, HistoryPayload, MarketRow (panel rows), Instrument, SearchMatch
        client.py      BymaApi protocol, BymaClient (retries, delay, concurrency cap), BymaAPIError
        source.py      CandleSeriesLoader, LoadReport, the byma_candles @dlt.source factory
        names.py       NameLoader: instrument_names (company and home ticker, profile lookups once per ticker)
      yahoo/       Yahoo Finance through yfinance (pandas stays inside client.py)
        models.py      ScreenedQuote, Candle, Fundamentals, EarningsEvent, Instrument (NaN -> None)
        client.py      YahooApi protocol, YFinanceClient
        universe.py    DEFAULT_ETFS, build_universe (top by traded value + ETFs + CEDEAR underlyings)
        (source.py also reads fundamentals of BYMA's local stocks as <symbol>.BA: byma_local_stocks)
        source.py      Budget, CandleLoader, SnapshotLoader, the yahoo_market @dlt.source
      indicators.py  indicators @dlt.source: IndicatorBuilder -> analytics.indicators,
                     signal_groups and signal_counts (replace); params benchmark, horizons, method, significance
scripts/
  export_openapi.py  writes ../frontend/openapi.{admin,user}.json (used by `make gen-api`)
  load_byma.py       typer CLI: candles, yahoo (both with --recover-from/--recover-to), seed,
                     cedears-sync, indicators, daily; runs record trigger cli (github inside Actions)
  users.py           typer CLI: alerts (--send), summary (--send, --user, --out), for every user
  sync_data.py       typer CLI: pull / push the Hugging Face snapshot (`make pull-data` / `push-data`)
  run_job.py         typer CLI of the run job (deploy/run.sh): `run <id>`, `chain`; restores and publishes the snapshot
typings/           local .pyi stubs for untyped dependencies (read by pyrefly)
tests/             pytest; `client` fixture = TestClient on a tmp DATA_DIR serving both apps' routes, each
                   with its own access check, as the local user (tests/app_runner.py: combined_app,
                   local_user_id). test_users.py: a header authenticator for two-user tests.
                   test_apps.py: the two apps import none of each other's code
                   `snapshots` fixture: data dirs that are slow to build (candles + dbt + indicators)
                   are built once per session by a pipeline_helpers.build_* function and copied per test
                   BYMA tests: `responses` + FakeByma (tests/byma_fixtures.py) over fixtures in
                   tests/fixtures/byma (MIT, keep the LICENSE file); `-m live` hits the real API
```

Package interfaces: import the packages `app.identity`, `app.users`, `app.web`, `app.market`, `app.warehouse`, `app.etl`, `app.etl.sources`, `app.etl.sources.byma`, `app.indicators` (`from app import indicators`), never their submodules. Imports are Google style and absolute (see "Imports" in the root CLAUDE.md).

## Conventions
- Type every route's return value (`-> PipelineRead`) and return Read models explicitly. FastAPI derives OpenAPI from it, which feeds the frontend types.
- Use sync `def` routes; they run in a threadpool and DuckDB/SQLite calls block.
- Errors: `raise HTTPException(status, "message")`; the frontend shows `detail`.
- New router: `app/admin_api/routers/<name>.py` (loads, the warehouse, shared configuration) or `app/user_api/routers/<name>.py` (anything a user reads or saves) with `router = APIRouter(prefix="/<name>", tags=["<name>"])`, then add it to `ROUTERS` in that app's `__init__.py`. User routes take `user_id: int = fastapi.Depends(access.current_user_id)` (or `user: models.User = fastapi.Depends(access.current_user)`) and pass it to every store.
- Reading analytical data: `from app import warehouse`, take `store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse)` and call `store.rows(Model, sql, **params)` (or `.frame()` / `.tables()`). Write portable SQL with named `:params` and quote identifiers with `warehouse.quote(schema, table)`. Pass only the params the query uses (build optional filters in Python). Do ranking, filtering and aggregation in SQL.
- Date logic goes through a `MarketClock` (a `market`/`clock` argument in sources; the calendar router's `get_today` dependency) so tests can pin "today". `MarketCalendar.is_trading_day` / `holiday` use the `holidays` package (Argentina for BYMA, NYSE).
- Recovery runs: a source in `etl.RECOVERABLE` takes `recover_from` / `recover_to` (ISO dates) and reloads that range without moving its cursors (BYMA: a bounded `dlt.sources.incremental`, which keeps no state; Yahoo: its own per-ticker state is left alone).
- SQLite: add `table=True` models in `models.py`. `init_db()` creates tables and adds new nullable or `server_default` columns to existing files; any other schema change needs `make clean` (or Alembic, once the project needs it).
- In TestClient, background tasks run before the response returns, so tests can assert on a run's final state right away.
- Logging: anything logged at WARNING or above under `app.*` during a pipeline run is stored on `Run.warnings` (deduplicated, capped at 100) and shown in the UI. Log with `extra=logs.INCOMPLETE` when requested data was skipped: the run then ends as `partial` instead of `success`.

## Indicators, targets, portfolio
- A new indicator: add the column to `IndicatorBar` (`indicators/models.py`), compute it in its family module, and add a `CATALOG` entry (family, kind, pane, plain-language definition and interpretation). `test_every_indicator_column_is_in_the_catalog` keeps the three in sync. Library calls (TA-Lib, arch, skfolio) take numpy arrays from `arrays.Prices` / `arrays.floats` and return through `arrays.column` (NaN -> null).
- A new vote: add a `votes.Rule` to `RULES` (family, lookback `bars`, reading, standard rule, and a statistical rule when a significance test applies); the grouping and the counts pick it up on the next `indicators` run.
- A new target method: implement `targets.TargetMethod.band` and register it in `METHODS` and the `Method` enum.
- A new strategy: add it to `portfolio.Strategy`, `STRATEGIES` (label, description) and `estimator()`; if it is a MeanRisk one, add it to `ENFORCE_CAP` and `capped()` so it honours the risk cap. Optimizer failures are reported per strategy, not raised.
- A new named-strategy rule (`app.strategies`): add the parameter to `InvestmentStrategy` and `RULE_FIELDS` (so it changes the fingerprint), apply it in `weights.target()` using only rows up to the decision day, add its history to `lookback_days()`, describe it in `describe()`, and add it to `sweep.parameters()` / `GRIDS` if it is numeric. Every predefined strategy needs an evidence text, references and an honest `strength`.
- trackio reads `TRACKIO_DIR` once at import: the tracker sets it to `DATA_DIR/trackio` before importing, and the test session pins it in `conftest.py`. Tests override `routers.portfolio.get_tracker`.

## BYMA source
- The API is undocumented. A new endpoint is one `Endpoint` constant in `endpoints.py` with the `Options` value the website sends for it (see the reference below). An HTTP 400 usually means a wrong `Options` header.
- Keep TLS verification on, and keep the literal `"Content-Type": "application/json"` key inside POST bodies (the API expects it).
- API payloads are validated into the models; rows reach dlt only via `.row()` (nulls dropped so dlt never sees all-null columns).
- Loaders depend on `BymaApi`, so tests can pass a fake. Transient HTTP errors (5xx/429) skip one series with a warning; 4xx errors fail the run.

## Commands (from backend/)
- `uv run pytest -n auto` (parallel, what `make test-api` runs), or `uv run pytest tests/test_etl.py -k name`; `uv run pytest -m live` for the live API
- `uv run ruff check --fix . && uv run ruff format .`
- `uv run pyrefly check`
- `uv add <pkg>` / `uv add --dev <pkg>`

## Reference for querying the BYMA API
**[carvalab/openbymadata](https://github.com/carvalab/openbymadata)** (Go, MIT) is the reference client this source was ported from. Check it before calling an endpoint we don't use yet, or when a request fails:
- `internal/api/endpoints.go`: every known path and its `Options` header.
- `internal/api/client.go`: base URL and the browser-like headers.
- `internal/api/{history,quote,market,securities,bonds,derivatives,company,search}.go`: request params and bodies per endpoint, and how responses are parsed.
- `internal/api/testdata/*.json`: recorded responses, one per endpoint (file name = path with `/` replaced by `_`). Copy the ones you need into `tests/fixtures/byma/` and keep its LICENSE file.
- `docs/MAINTAINING.md`, `DEBUG.md`: how they track API changes.

Fetch files with `curl -sL https://raw.githubusercontent.com/carvalab/openbymadata/main/<path>`.

When an endpoint isn't there, the website itself is the source of truth. Download `https://open.bymadata.com.ar/` into the scratchpad, find its `main.<hash>.js` and search it. Request bodies sit next to each path, and the HTTP interceptor holds the lists of paths per `Options` value (`technical-details`, `renta-variable`, `dashboard`, ...). Probe live endpoints with one request at a time, using `BymaClient` and a temporary `Endpoint`. The upstream answers 503 when it is hit too hard.
