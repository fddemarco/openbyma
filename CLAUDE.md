# OpenBYMA

Track, analyze and alert on BYMA market data.

Stack:
- **backend/**: FastAPI (Python 3.12, uv), dlt, DuckDB, SQLModel/SQLite
- **frontend/**: Vue 3 + Vite + TypeScript + Tailwind v4
- **transform/**: dbt-duckdb project
- **infra/gcp/** + **deploy/**: Terraform and the container image for Google Cloud (Cloud Run, GCS; the app database stays on Neon); see `infra/gcp/README.md`

## Architecture

```
UI ──/api (vite proxy)──▶ FastAPI ──┬─▶ SQLite  data/app.sqlite       config: pipelines, run history (SQLModel)
                                    └─▶ DuckDB  data/warehouse.duckdb loaded data (dlt) + dbt models
```

- A **pipeline** is a row in SQLite: `name`, `source` (a key in `app.etl.SOURCES`), `dataset` (DuckDB schema) and `params` (kwargs passed to the source factory).
- `POST /api/pipelines/{id}/run` creates a `Run` row and runs dlt as a background task. Runs execute one at a time. WARNING logs emitted during a run are stored on `Run.warnings` and shown on the Runs page.
- `/api/data/*` browses the warehouse; `/api/calendar` aggregates data and runs per market date.
- `POST /api/transform/run` runs `dbt build` in-process against the same DuckDB file.
- Everything under `data/` is local state and gitignored (`make clean` resets it). Logs go to `data/logs/app.log`.

## Commands

| Task | Command |
|---|---|
| Install deps, git hooks and Playwright's Chromium (project-local) | `make install` |
| Run API (:8000) + UI (:5173) (from Claude Code: each through `.claude/bin/session-bound`, see `run-dev`) | `make dev` |
| All tests | `make test` (`make test-api` / `make test-web`); with coverage: `make coverage` |
| Lint + type check (ruff, pyrefly, vue-tsc, prettier) | `make lint` |
| Every pre-commit hook | `make precommit` |
| Format | `make fmt` |
| Regenerate TS API types | `make gen-api` |
| dbt build (API stopped) | `make dbt-build` |
| Load BYMA data (API stopped; with the API up use `curl -X POST localhost:8000/api/pipelines/<id>/run`) | `make byma-candles` (`ARGS="--symbols GGAL"`) |
| Daily chain: candles, dbt build, indicators (API stopped; with the API up use Run now on Pipelines, or set `DAILY_RUN_AT`) | `make daily` |
| Live BYMA API smoke test | `make test-live` |
| Terraform fmt, validate and offline plan tests | `make infra-check` |

Run Python through uv (`cd backend && uv run ...`) and JS through pnpm (`cd frontend && pnpm ...`). Never use pip or npm.

## BYMA data
The `byma-candles` pipeline (id 1) loads daily candles, index candles and instruments into the DuckDB schema `byma`. The README has the tables, params, daily workflow and data caveats (no-trade bars, all-zero answers on closed days, the index `M` rebase). Keep its "What's loaded" section current. Open work (bugs, missing features, verification tasks) lives in `TODO.md`. To query the BYMA API (endpoints, `Options` headers, request bodies), use [carvalab/openbymadata](https://github.com/carvalab/openbymadata) as the reference; `backend/CLAUDE.md` says where to look in it.

## Rules

1. **Warehouse access goes through `app.warehouse`.** Queries use the `Warehouse` protocol (FastAPI dependency `get_warehouse`). DuckDB allows one read-write process per file; the API, dlt and dbt share one connection, so never call `duckdb.connect()` on the warehouse elsewhere, and don't open the file from another process while the API runs.
2. **After changing any API route or model, run `make gen-api`.** Never edit `frontend/src/lib/api/schema.d.ts` by hand.
3. Response models are `*Read` classes in `app/models.py` (or pydantic models next to the router). Return them explicitly (`PipelineRead.model_validate(row)`), not table models.
4. Add tests with every change. Run `make lint test` before calling a task done. For UI changes, also check the page in the headless browser (Playwright MCP server from `.mcp.json`; workflow in the `run-dev` skill): tests mock the charts and can't see layout. The pre-commit hooks (installed by `make install`) enforce lint and type checks on commit and tests on push; never bypass them with `--no-verify`.
5. A Claude Code hook auto-formats edited files (ruff, prettier).
6. **No process outlives the session; stop servers when you finish.** Start the API, Vite and trackio only for a check, as background tasks through the wrapper (`.claude/bin/session-bound make dev-api`), and stop them (`TaskStop`) as soon as it's done; restarting takes seconds. The wrapper stops its command when Claude Code exits, even after a crash. A `PreToolUse` hook denies background commands without it and any detaching (`&`, `nohup`, `setsid`, `disown`). The `Stop` and `SessionEnd` hooks also stop this session's servers at the end of every turn and of the session. Details in the `run-dev` skill.
7. **Keyboard characters only.** Write code, comments, tests and docs with characters you can type on a plain keyboard (ASCII): `->` not an arrow, `x` not a multiplication sign, `...` not an ellipsis, `-` not a dash. In UI templates, write symbols as HTML entities (`&rarr;`, `&times;`, `&darr;`, `&middot;`). In TypeScript strings, use `\u` escapes (`"\u2192"`). Older files still contain such characters; replace them when you edit those lines.
8. **Laptop view only.** The UI targets laptop screens (about 1280 px wide). Don't build or check mobile layouts.

## Engineering conventions

These come from the project owner's review feedback; follow them in all new code.

**Types**
- Annotate every function argument and return value (ruff `ANN` enforces it). pyrefly (strict preset) must pass.
- Never silence a checker with `# type: ignore`, `# pyrefly: ignore`, `# noqa` or `# fmt: skip`. Fix the code; when a library lacks types, add a stub under `backend/typings/` (see its README) or a `types-*` package.
- Prefer pydantic models, then dataclasses, over untyped dicts. Plain dicts only at genuine JSON boundaries: request bodies, query params, pipeline `params`, and rows handed to dlt (`model.row()`).

**Design**
- Use classes where there is state or behaviour to group (clients, loaders, calendars, builders); use functions for small utilities and higher-order glue. Don't use `@property` or `@staticmethod`: write a regular method, or a module-level function. `@classmethod` is fine for alternate constructors and pydantic validators.
- Depend on abstractions (dependency inversion): consumers type against `typing.Protocol`s (`Warehouse`, `SQLEngine`, `MarketClock`, `BymaApi`), not concrete classes. Prefer Protocols over abstract base classes.
- Each package's `__init__.py` is its public interface (`__all__`). From another package, import the package (`from app import market`, then `market.BYMA`), never its submodules. Modules inside a package import their siblings (`from app.indicators import arrays`).
- Inject dependencies (constructor arguments, FastAPI dependencies, the `MarketCalendar(clock=...)`), so tests swap them without monkeypatching. Monkeypatching is a last resort.

**Imports** (Google style)
- Import packages and modules, not the names inside them: `import fastapi` then `fastapi.APIRouter`, `import pydantic` then `pydantic.BaseModel`, `from app import warehouse` then `warehouse.Warehouse`. Don't write `from package.subpackage.module import Name`.
- Exceptions:
  - names from `typing` and `collections.abc`;
  - an `__init__.py` re-exporting its own submodules' names to form the package interface.
- `as` only for the standard aliases (`np`, `npt` for `numpy.typing`, `pl`, `pa`) or to resolve a clash (`from app import models as app_models`). When a variable would shadow a module, rename the variable (`store: warehouse.Warehouse`).
- Absolute imports only; ruff `TID252` bans relative ones.
- Every module under `backend/app` and `backend/scripts` follows this rule. Some older tests still use `from module import Name`: convert a test file when you change it substantially, and write new ones in this style.

**Data**
- Dates and times: pendulum for every computation (now, timezones, parsing, arithmetic). Internal pydantic models use `pydantic_extra_types.pendulum_dt` types. Stdlib `date`/`datetime` appear only at boundaries (SQLModel tables, API schemas and params, DuckDB results) and are converted with `app.market.as_date` / `MarketClock.market_date_of`.
- Querying: prefer SQL over dataframe logic (filter, sort, rank and aggregate in SQL). Write portable SQL through `Warehouse` (named `:params`, `information_schema`, no engine-specific functions); sqlglot transpiles it to the engine's dialect. Use polars, never pandas, for any frame handling.
- The CLI uses typer.

**Style**
- Comments only for business definitions or the reason behind a non-obvious implementation choice. No comments that restate the code, no section-divider comments.
- Descriptive names: no abbreviations and no names of 3-4 letters (`response`, not `rspn` or `resp`), except loop and comprehension variables. Never use reserved or soft keywords (`type`, `match`, `case`) as names; for API fields called `type`, use an alias (`instrument_type: str = Field(alias="type")`).
- Logging: `log = logging.getLogger(__name__)` per module. WARNING means "a user should see this" (it shows up on the Runs page); INFO for progress; DEBUG for per-request detail.

## Skills

Use these project skills (in `.claude/skills/`) for common tasks:
- `add-pipeline`: add a new dlt source
- `add-endpoint`: add an API endpoint
- `add-page`: add a UI page
- `choose-chart`: pick lightweight-charts, Vega-Lite or plain HTML for a chart, and build it with the project's conventions
- `run-dev`: start, verify and debug the app locally, including checking pages in a headless browser (Playwright MCP)
- `add-dbt-model`: add a dbt model
- `start-session`: begin a session by gathering context (`TODO.md`, git, environment, data, market hours) and offering next-step options
- `finish-session`: end a session by updating `TODO.md` (remove what was done, add new bugs and missing features)

See also `backend/CLAUDE.md`, `frontend/CLAUDE.md` and `docs/visual-identity.md` (tokens, type, charts, voice).
