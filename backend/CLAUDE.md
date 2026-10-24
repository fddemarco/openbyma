# Backend (FastAPI)

```
app/
  main.py        app factory; routers mounted under /api
  config.py      Settings (env / ../.env): DATA_DIR, CORS_ORIGINS
  db.py          SQLite engine + get_session dependency
  warehouse.py   shared DuckDB connection, used via `with cursor() as cur:`
  logs.py        configure_logging() (stderr + DATA_DIR/logs/app.log, LOG_LEVEL) and capture_warnings()
  models.py      SQLModel tables + Create/Update/Read schemas
  routers/       one module per resource; each exposes `router`
  etl/
    registry.py  SOURCES: source key -> dlt source factory
    sources/     one module per dlt source
      byma/      BYMA Open Data: endpoints.py (registry incl. Options header), client.py, transforms.py, source.py
    runner.py    executes a pipeline run with dlt and records the result
scripts/export_openapi.py   writes ../frontend/openapi.json (used by `make gen-api`)
scripts/load_byma.py        CLI for the BYMA pipelines (`make byma-candles` / `make byma-snapshots`)
tests/           pytest; the `client` fixture gives a TestClient on a tmp DATA_DIR
                 BYMA tests mock HTTP with `responses` + fixtures in tests/fixtures/byma (MIT, keep LICENSE file)
```

## Conventions
- Type every route's return value (`-> PipelineRead`). FastAPI derives `response_model` and OpenAPI from it, which feeds the frontend types.
- Use sync `def` routes. They run in a threadpool, and DuckDB/SQLite calls block.
- Errors: `raise HTTPException(status, "message")`. The frontend shows `detail`.
- New router: create `app/routers/<name>.py` with `router = APIRouter(prefix="/<name>", tags=["<name>"])`, then add it to the tuple in `app/main.py`.
- New SQLite table: add a `table=True` model in `models.py`. `init_db()` creates tables on startup, and there are no migrations. For schema changes to existing tables during development, run `make clean` or add Alembic when the project needs it.
- DuckDB SQL: always pass values as parameters (`?`). Quote identifiers with `_quote()` from `routers/data.py`.
- In TestClient, background tasks run before the response returns, so tests can assert on a run's final state right away.
- Logging: `log = logging.getLogger(__name__)` in each module, never `print` (except CLI output). Anything logged at WARNING or above under `app.*` during a pipeline run is stored on `Run.warnings` and shown in the UI. Use WARNING for things a user should see, INFO for progress, and DEBUG for per-request detail.
- New columns on existing SQLite tables: `init_db()` adds them automatically when they are nullable or have a `server_default` (`db.add_missing_columns`). Other schema changes need `make clean`.

## BYMA source
- The API is undocumented. A new endpoint is one `Endpoint` constant in `endpoints.py`, with the `Options` value the website sends for it (copy it from carvalab/openbymadata `internal/api/endpoints.go`). An HTTP 400 usually means a wrong `Options` header.
- Keep TLS verification on. Keep the literal `"Content-Type": "application/json"` key inside POST bodies, because the API expects it.
- `pytest -m live` (`make test-live`) hits the real API. It is excluded from the default run.

## Commands (from backend/)
- `uv run pytest -q`, or `uv run pytest tests/test_etl.py -k name`
- `uv run ruff check --fix . && uv run ruff format .`
- `uv add <pkg>` / `uv add --dev <pkg>`
