---
name: add-dbt-model
description: Add or change a dbt model (staging/marts) in transform/ that builds on dlt-loaded DuckDB tables. Use for SQL transformations of loaded data.
---

# Add a dbt model

Layout: `transform/models/sources.yml` declares the dlt-loaded tables. `staging/` holds 1:1 cleaned views (schema `staging`), and `marts/` holds business tables (schema `marts`).

1. **Declare the source** if it's new. In `transform/models/sources.yml`, add the table under the matching schema. The schema is the pipeline's `dataset`, `raw` by default.
2. **Staging model** `transform/models/staging/stg_<table>.sql`: rename, cast and dedupe only.
   ```sql
   select id as <entity>_id, ... from {{ source('raw', '<table>') }}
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
- The template's sample models (`stg_orders`, `daily_revenue`) read `raw.orders` and fail until replaced; remove them when adding the first BYMA model.
- Never connect to the DuckDB file from a second process while the API is running.
