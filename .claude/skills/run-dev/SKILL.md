---
name: run-dev
description: Start the app locally, verify it works end-to-end (API smoke test, pages in a headless browser through the Playwright MCP server), and debug common local issues (ports, DuckDB locks, stale types). Use when asked to run, smoke-test or debug the dev environment.
---

# Run & verify locally

## Start
- First time: `make install`.
- Both apps: `make dev`. Admin API at http://localhost:8000 (docs at `/docs`) with its UI at http://localhost:5173; user API at http://localhost:8001 with its UI at http://localhost:5174. Locally everyone is `LOCAL_USER_EMAIL` and is the admin.
- The user API keeps its own warehouse copy (`data/user`), restored at start from the snapshot. With no GCS or Hugging Face settings, that is `data/published`: press **Push** on the admin Calendar page (or `make push-data`), then restart the user API to see new data.
- When you start them yourself, start each one as its own background task through the session wrapper, so you can read each one's logs. Start only the app you are checking:
  ```bash
  .claude/bin/session-bound make dev-admin-api   # run_in_background: true
  .claude/bin/session-bound make dev-admin-web   # run_in_background: true
  .claude/bin/session-bound make dev-user-api    # run_in_background: true
  .claude/bin/session-bound make dev-user-web    # run_in_background: true
  .claude/bin/session-bound make trackio         # only for the Portfolio iframe
  ```
  No process may outlive the Claude Code session. `session-bound` watches the Claude Code process and stops the command's whole process group when it exits, even after a crash. A `PreToolUse` hook (`.claude/hooks/guard_background.py`) denies background commands without the wrapper, and any detaching (`&`, `nohup`, `setsid`, `disown`).
- Stop them as soon as the check is done (`TaskStop` on each background task). Don't leave servers running between tasks or at the end of a turn: restarting takes seconds. As backstops, the `Stop` and `SessionEnd` hooks (`.claude/hooks/stop_dev_servers.py`) stop any uvicorn, Vite or trackio server this session started. They leave servers the user started in their own terminal alone.

## Smoke test (API)
```bash
curl -s localhost:8000/api/health
curl -s localhost:8000/api/pipelines | python3 -m json.tool        # byma-candles (1)
curl -s -X POST localhost:8000/api/pipelines/1/run                  # refresh candles
curl -s localhost:8000/api/runs | python3 -m json.tool              # status, rows_loaded, warnings
curl -s localhost:8000/api/data/tables
curl -s "localhost:8000/api/calendar?start=2026-10-01&end=2026-10-31" | python3 -m json.tool
curl -s localhost:5173/api/health                                   # through the admin UI's Vite proxy
curl -s localhost:8001/api/me | python3 -m json.tool                # the user API: who you are
curl -s localhost:8001/api/holdings | python3 -m json.tool          # your holdings only
```
Without the API running, load with the typer CLI instead: `make byma-candles` (`cd backend && uv run python -m scripts.load_byma --help`).

## Verify in a browser (Playwright MCP)
Component tests mock `lightweight-charts` and run in jsdom, so they miss layout, canvas rendering and chart-library assertions. Check every UI change in a real browser before calling it done. `.mcp.json` provides a headless Chromium through the project `playwright` MCP server (`mcp__playwright__browser_*` tools, loaded through ToolSearch). `make install` downloads the browser into `frontend/node_modules`.

1. Start the app's API and Vite (and trackio for the Portfolio iframe) through `session-bound`, as in "Start", and wait until `curl -s localhost:5173/api/health` (admin) or `localhost:5174/api/health` (user) answers.
2. `browser_navigate` to the page. The first snapshot can come before the API data arrives, and an empty grid or chart may only be loading. Take the screenshot again, or `browser_wait_for` some text the data renders, before you report a bug.
3. Exercise the feature: `browser_click`, `browser_hover`, `browser_type` (with `slowly: true` for comboboxes that react to keys) and `browser_press_key` (Enter, Escape). Use `browser_evaluate` for DOM facts a screenshot can't show reliably: `aria-expanded`, element sizes, scroll widths.
4. Read `browser_console_messages` (level `warning`). Vue's "Unhandled error during execution of mounted hook" and lightweight-charts assertions (`data must be asc ordered by time`) show up only here. The page just goes blank. The 404 for `/favicon.ico` is known and harmless.
5. Charts: take a screenshot of the `.tv-lightweight-charts` element with `scale: "device"`. Pane heights are the heights of the rows of that element's `<table>`.
6. Check the laptop view only, at the browser's default 1280x720 viewport. The app targets laptops: don't resize to phone widths or report mobile layout issues. Load each page with `browser_navigate`, not `history.pushState`.
7. Run `browser_close` to quit the headless Chromium, and stop the servers you started (see "Start"). The Playwright MCP server process itself belongs to Claude Code and stops with the session; leave it running.

Screenshots, snapshots and console logs are written to `.playwright-mcp/` (gitignored). Headless Chromium has fewer fonts than a desktop browser. A symbol drawn as an empty box may be a font the headless browser lacks, not a bug in the page; note it. UI symbols are written as HTML entities (see "Characters" in `CLAUDE.md`).

## Logs
Console plus `data/logs/app.log`. Set `LOG_LEVEL=DEBUG` in `.env` to see every BYMA request. Run warnings are on the Runs page and in `GET /api/runs`.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `IO Error: Could not set lock on file ... warehouse.duckdb` | Another process holds DuckDB, e.g. a second admin API, a `duckdb` CLI, or `make dbt-build` while the admin API runs. Stop it. Find it with `lsof data/warehouse.duckdb`. The user API uses `data/user/warehouse.duckdb`. |
| `Address already in use` | `lsof -i :8000 -i :8001 -i :5173 -i :5174`, or pick other ports: `make dev API_PORT=8100 USER_API_PORT=8101 WEB_PORT=5273 USER_WEB_PORT=5274`. |
| User UI shows no prices | Its warehouse copy is empty: publish from the admin app (Push) and restart `dev-user-api`. |
| Frontend type errors after a backend change | `make gen-api` |
| SQLite errors after a model change | New nullable or defaulted columns are added on startup; other changes need `make clean` (deletes local data) |
| BYMA run failed with HTTP 400 | Wrong `Options` header for that endpoint (`app/etl/sources/byma/endpoints.py`); check with `make test-live` |
| A series was skipped with HTTP 503/429 | Transient upstream error; the next run catches up |
| Commit or push rejected | A pre-commit hook failed (lint, types or tests). Run `make precommit` and fix; don't use `--no-verify` |
| Bash call denied: "Background commands must run through .claude/bin/session-bound" or "Detaching a process" | Start it as `.claude/bin/session-bound <command>` with `run_in_background: true`. Quote the word if you only mean to search for it (`grep 'setsid'`). |
| Run stuck in `running` after a crash or restart | It was interrupted. Runs left `pending`/`running` for 3 hours are marked failed at API startup and before the next run of that pipeline; trigger the run again. |
| No `mcp__playwright__*` tools | Restart Claude Code and approve the project `playwright` server (`/mcp` shows its status) |
| Playwright says the browser is missing | `make install` (downloads Chromium into `frontend/node_modules`; `PLAYWRIGHT_BROWSERS_PATH=0`) |
| A page is blank in the browser, but its tests pass | Read `browser_console_messages`: a component threw on mount |
| Want to inspect data by hand | With the API running, use the Data or Calendar page, or `GET /api/data/tables/{schema}/{table}`. With the API stopped: `cd backend && uv run python -c "import duckdb; print(duckdb.connect('../data/warehouse.duckdb', read_only=True).sql('show all tables'))"` |
