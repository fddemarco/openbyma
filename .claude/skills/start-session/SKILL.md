---
name: start-session
description: Start a work session by gathering context (TODO.md, git state, environment, local data, market hours) and then asking the user which next step to take from a short list of options. Use when the user says to start or begin a session, asks where things stand, or wants to pick up the to-do list without naming an item.
---

# Start the session

Counterpart of `finish-session`. Gather context first and change nothing. Then let the user choose what to work on.

## 1. Gather context

Run the independent checks in parallel.

- **To-do list:** read `TODO.md` in full. Note the commit on its `_Last updated_` line.
- **Repo state:**
  ```bash
  git status --short
  git branch --show-current
  git log --oneline -10
  git log --oneline <recorded-commit>..HEAD   # commits TODO.md doesn't account for yet
  git stash list
  ```
  If there are uncommitted changes, skim `git diff --stat` and the diff, and work out whether they are an unfinished task from the last session. Commits after the recorded one may have closed items: check them before you offer those items.
- **Environment:** `backend/.venv`, `frontend/node_modules` and `.git/hooks/pre-commit` / `pre-push` exist (if not: `make install`). Check whether the API is up (`curl -s -m2 localhost:8000/api/health`) and whether anything holds DuckDB (`lsof data/warehouse.duckdb`). That decides whether loads and dbt go through `curl` or the CLI. Check that the `mcp__playwright__*` tools are in the deferred tool list: they make browser verification items doable now.
- **Local data:** latest `trade_date` in `byma.candles` and the last few runs with their status and warnings. If the API is up, use `GET /api/runs` and `GET /api/data/tables`. If it is down, open the warehouse read-only (`duckdb.connect(path, read_only=True)` from `backend/`). Compare the data with the last business day.
- **Clock:** today's date and Buenos Aires time (`TZ=America/Argentina/Buenos_Aires date`). Intraday verification needs a business day between 10 and 17 hs; post-close checks need a business day after 17 hs.

Skip `make lint test` here; it is slow. Offer it as an option instead, unless the uncommitted changes look broken.

## 2. Summarize

Write a few lines, no more:
- Repo: branch, uncommitted work, commits that `TODO.md` doesn't cover yet.
- Environment: anything missing; whether the API is up.
- Data: last loaded trading day, and whether it is behind. Recent failed runs or new warnings.
- Open work: the number of bugs, features and verification items, plus any item that looks stale (already done) or blocked.

## 3. Offer next steps

Use `AskUserQuestion` with 2–4 concrete options, recommended first. Each option names the `TODO.md` item(s) and the first action. Choose them in this order:
1. Finishing uncommitted work from the last session, if there is any.
2. Bugs that break commands or corrupt data, then bugs that block a feature.
3. Missing features, in list order.
4. Verification items that can be done **now** (given the clock and environment), and refreshing stale data (`byma-candles`).
5. Running the baseline (`make lint test`) when nothing else is urgent or the state is uncertain.

Put related small items together into one option (e.g. "Fix the two loader bugs"). The user can always answer "Other".

After the user answers, start on the chosen work using the matching project skill (`add-pipeline`, `add-endpoint`, `add-page`, `add-dbt-model`, `run-dev`). Keep a list of what you find but don't fix; `finish-session` turns it into `TODO.md` items.
