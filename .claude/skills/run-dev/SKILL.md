---
name: run-dev
description: Start the app locally, verify it works end-to-end, and debug common local issues (ports, DuckDB locks, stale types). Use when asked to run, smoke-test or debug the dev environment.
---

# Run & verify locally

## Start
- First time: `make install`.
- Both servers: `make dev`. API at http://localhost:8000 (docs at `/docs`), UI at http://localhost:5173.
- When you start them yourself, run them as background processes: `make dev-api` and `make dev-web` separately, so you can read each one's logs.

## Smoke test (API)
```bash
curl -s localhost:8000/api/health
curl -s localhost:8000/api/pipelines | python3 -m json.tool        # byma-candles (1), byma-snapshots (2)
curl -s -X POST localhost:8000/api/pipelines/1/run                  # refresh candles
curl -s localhost:8000/api/runs | python3 -m json.tool              # status, rows_loaded, warnings
curl -s localhost:8000/api/data/tables
curl -s "localhost:8000/api/calendar?start=2026-10-01&end=2026-10-31" | python3 -m json.tool
curl -s localhost:5173/api/health                                   # through the Vite proxy
```
Without the API running, load with the typer CLI instead: `make byma-candles` / `make byma-snapshots` (`cd backend && uv run python -m scripts.load_byma --help`).

## Logs
Console plus `data/logs/app.log`. Set `LOG_LEVEL=DEBUG` in `.env` to see every BYMA request. Run warnings are on the Runs page and in `GET /api/runs`.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `IO Error: Could not set lock on file ... warehouse.duckdb` | Another process holds DuckDB, e.g. a second API, a `duckdb` CLI, or `make dbt-build` while the API runs. Stop it. Find it with `lsof data/warehouse.duckdb`. |
| `Address already in use` | `lsof -i :8000` / `:5173`, or use `make dev API_PORT=8001 WEB_PORT=5174`. |
| Frontend type errors after a backend change | `make gen-api` |
| SQLite errors after a model change | New nullable or defaulted columns are added on startup; other changes need `make clean` (deletes local data) |
| BYMA run failed with HTTP 400 | Wrong `Options` header for that endpoint (`app/etl/sources/byma/endpoints.py`); check with `make test-live` |
| A series was skipped with HTTP 503/429 | Transient upstream error; the next run catches up |
| Commit or push rejected | A pre-commit hook failed (lint, types or tests). Run `make precommit` and fix; don't use `--no-verify` |
| Run stuck in `running` after a crash or restart | It was interrupted. Trigger the run again. |
| Want to inspect data by hand | With the API running, use the Data or Calendar page, or `GET /api/data/tables/{schema}/{table}`. With the API stopped: `cd backend && uv run python -c "import duckdb; print(duckdb.connect('../data/warehouse.duckdb', read_only=True).sql('show all tables'))"` |
