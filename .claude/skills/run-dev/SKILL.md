---
name: run-dev
description: Start the app locally, verify it works end-to-end (API smoke test, pages in a headless browser through the Playwright MCP server), and debug common local issues (ports, DuckDB locks, stale types). Use when asked to run, smoke-test or debug the dev environment.
---

# Run & verify locally

## Start
- First time: `make install`.
- Both servers: `make dev`. API at http://localhost:8000 (docs at `/docs`), UI at http://localhost:5173.
- When you start them yourself, run them as background processes: `make dev-api` and `make dev-web` separately, so you can read each one's logs.

## Smoke test (API)
```bash
curl -s localhost:8000/api/health
curl -s localhost:8000/api/pipelines | python3 -m json.tool        # byma-candles (1)
curl -s -X POST localhost:8000/api/pipelines/1/run                  # refresh candles
curl -s localhost:8000/api/runs | python3 -m json.tool              # status, rows_loaded, warnings
curl -s localhost:8000/api/data/tables
curl -s "localhost:8000/api/calendar?start=2026-10-01&end=2026-10-31" | python3 -m json.tool
curl -s localhost:5173/api/health                                   # through the Vite proxy
```
Without the API running, load with the typer CLI instead: `make byma-candles` (`cd backend && uv run python -m scripts.load_byma --help`).

## Verify in a browser (Playwright MCP)
Component tests mock `lightweight-charts` and run in jsdom, so they miss layout, canvas rendering and chart-library assertions. Check every UI change in a real browser before calling it done. `.mcp.json` provides a headless Chromium through the project `playwright` MCP server (`mcp__playwright__browser_*` tools, loaded through ToolSearch). `make install` downloads the browser into `frontend/node_modules`.

1. Start `make dev-api` and `make dev-web` in the background (also `make trackio` for the Portfolio iframe), and wait until `curl -s localhost:5173/api/health` answers.
2. `browser_navigate` to the page. The first snapshot can come before the API data arrives, and an empty grid or chart may only be loading. Take the screenshot again, or `browser_wait_for` some text the data renders, before you report a bug.
3. Exercise the feature: `browser_click`, `browser_hover`, `browser_type` (with `slowly: true` for comboboxes that react to keys) and `browser_press_key` (Enter, Escape). Use `browser_evaluate` for DOM facts a screenshot can't show reliably: `aria-expanded`, element sizes, scroll widths.
4. Read `browser_console_messages` (level `warning`). Vue's "Unhandled error during execution of mounted hook" and lightweight-charts assertions (`data must be asc ordered by time`) show up only here. The page just goes blank. The 404 for `/favicon.ico` is known and harmless.
5. Charts: take a screenshot of the `.tv-lightweight-charts` element with `scale: "device"`. Pane heights are the heights of the rows of that element's `<table>`.
6. Mobile: `browser_resize` to 390×844 and check that nothing scrolls sideways:
   ```js
   () => { const d = document.documentElement; return { scrollWidth: d.scrollWidth, clientWidth: d.clientWidth,
     wide: [...document.querySelectorAll("body *")].filter((e) => e.getBoundingClientRect().right > d.clientWidth + 1
       && !e.closest("[class*=overflow-x]")).slice(0, 5).map((e) => e.tagName + "." + e.className) }; }
   ```
   Wide tables inside `overflow-x-auto` are fine. Load each page with `browser_navigate`, not `history.pushState`.
7. When you're done, `browser_resize` back to 1280×720 so the next check starts at desktop width.

Screenshots, snapshots and console logs are written to `.playwright-mcp/` (gitignored). Headless Chromium has fewer fonts than a desktop browser. A symbol drawn as an empty box (for example the ⓘ, U+24D8) may be a font the headless browser lacks, not a bug in the page; note it, and prefer inline SVG icons in new code.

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
| No `mcp__playwright__*` tools | Restart Claude Code and approve the project `playwright` server (`/mcp` shows its status) |
| Playwright says the browser is missing | `make install` (downloads Chromium into `frontend/node_modules`; `PLAYWRIGHT_BROWSERS_PATH=0`) |
| A page is blank in the browser, but its tests pass | Read `browser_console_messages`: a component threw on mount |
| Want to inspect data by hand | With the API running, use the Data or Calendar page, or `GET /api/data/tables/{schema}/{table}`. With the API stopped: `cd backend && uv run python -c "import duckdb; print(duckdb.connect('../data/warehouse.duckdb', read_only=True).sql('show all tables'))"` |
