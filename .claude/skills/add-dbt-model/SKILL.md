---
name: add-dbt-model
description: Add or change a dbt model (staging/marts) in transform/ that builds on dlt-loaded DuckDB tables. Use for SQL transformations of loaded data.
---

# Add a dbt model

Layout: `transform/models/sources.yml` declares the dlt-loaded tables. `staging/` holds 1:1 cleaned views (schema `staging`), and `marts/` holds business tables (schema `marts`).

1. **Declare the source** if it's new. In `transform/models/sources.yml`, add the table under the matching schema. The schema is the pipeline's `dataset` (`byma` for the BYMA pipelines).
2. **Staging model** `transform/models/staging/stg_<source>__<table>.sql`: rename, cast and dedupe only.
   ```sql
   select <columns> from {{ source('byma', '<table>') }}
   ```
3. **Mart model** `transform/models/marts/<name>.sql`: joins and aggregates over `{{ ref('stg_...') }}`.
4. **Tests**: add columns to the `schema.yml` next to the model, with `data_tests: [unique, not_null]` on keys.
5. **Run**:
   - With the API running: `curl -X POST localhost:8000/api/transform/run`, or `?select=<model>+` to build that model and everything downstream of it.
   - With the API stopped: `make dbt-build`.
   - In tests, `backend/tests/test_transform.py` shows the flow (load with dlt, then `POST /api/transform/run`). Extend it if the model matters.
6. Check the results in the UI's Data page. Mart tables show up under `marts.`; staging models are views and aren't listed.

Notes:
- dbt runs on DuckDB, but the warehouse is meant to stay engine-agnostic: prefer standard SQL (window functions in a subquery instead of `qualify`, `count(*) filter (where ...)`, `cast(... as date)`) and use DuckDB-only features only when there is no portable form.
- BYMA tables live in the `byma` schema (`candles`, `index_candles`, `quotes`, `panels`, `instruments`). Filter `volume > 0` for OHLC analysis (no-trade bars carry the close forward), and handle the index `M` series break on 2026-10-21.
- Existing models: `stg_byma__candles` (adds `traded`), `stg_byma__index_candles`, `marts.daily_returns`, `marts.index_daily_returns` (flags `is_series_break`). Build on them instead of re-reading the sources. List new models in the README's "What's loaded" section.
- The build fails while `byma.candles` / `byma.index_candles` don't exist (fresh `data/`): load `byma-candles` first.
- Never connect to the DuckDB file from a second process while the API is running.
