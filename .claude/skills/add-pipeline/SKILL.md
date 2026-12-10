---
name: add-pipeline
description: Add a new dlt data source (API, file, database) that pipelines can load into DuckDB. Use when the user wants to ingest or extract data from a new source.
---

# Add a dlt source

A source is a factory exported by `app.etl.sources` and registered in `SOURCES` (`backend/app/etl/registry.py`). A pipeline row in SQLite points at it by key and passes its `params` JSON as keyword arguments. Follow the root `CLAUDE.md` engineering conventions; `app/etl/sources/byma/` is the reference implementation. For a new BYMA endpoint, look up its path, `Options` header and body in [carvalab/openbymadata](https://github.com/carvalab/openbymadata) first (see "Reference for querying the BYMA API" in `backend/CLAUDE.md`).

## Layout

Small sources can be one module (`indicators.py`; `backend/tests/sample_source.py` is a minimal offline one). Anything with an API client gets a package:

```
app/etl/sources/<name>/
  __init__.py   public interface (__all__): the source factory and anything tests or other packages use
  models.py     pydantic models for payloads and rows (aliases for API names, validators for coercion)
  client.py     <Name>Api Protocol + the HTTP client (dlt.sources.helpers.requests: retries, backoff)
  source.py     loader classes (fetch, filter, warn) + the @dlt.source factory that wires them
```

## Steps

1. **Models first.** Validate every payload into a pydantic model. Rows go to dlt as `model.model_dump(exclude_none=True)` (dlt can't type columns that only ever receive nulls). Use pendulum types (`pydantic_extra_types.pendulum_dt`) for dates and times.
2. **Client behind a Protocol.** Loaders take the Protocol, not the concrete client, so tests can pass fakes. Keep TLS verification on and never hardcode secrets (read them from `params` or the environment, and document them).
3. **Loader logic in classes, wiring in the factory.**
   ```python
   @dlt.source(name="<name>")
   def <name>_source(
       symbols: Sequence[str] = (), clock: market.MarketClock = market.BYMA
   ) -> list[resource.DltResource]:
       client = <Name>Client()
       return [ItemLoader(client, clock).resource()]
   ```
   - Imports are Google style and absolute (`from app import market`, `from dlt.extract import resource`); see "Imports" in the root CLAUDE.md.
   - A source that derives data already in the warehouse (like `indicators`) takes a `store: warehouse.Warehouse | None` argument and reads through it; use `write_disposition="replace"` and yield an Arrow table.
   - Every factory argument is configurable from the UI through `params`; give safe defaults. Dependencies such as clocks or clients are arguments too, so tests inject them.
   - Choose `write_disposition` deliberately: `append` for event logs, `merge` (needs a `primary_key`) for entities, `replace` for small reference tables.
   - Incremental loads: `dlt.sources.incremental("<cursor>", initial_value=..., lag=...)` as a resource argument. When each entity needs its own cursor, create one resource per entity (all with the same `table_name`).
   - Set `columns` hints for types that matter, plus `schema_contract={"columns": "evolve", "data_type": "freeze"}` so an upstream type change fails loudly.
   - Log a WARNING for anything a user should know about (it is shown on the Runs page): empty or all-zero answers, skipped data, transient errors. Fail the run on errors that mean the request itself is wrong.
4. **Export and register.** Add the factory to the package `__init__.__all__`, to `app/etl/sources/__init__.py`, and to `SOURCES`.
5. **Test** in `backend/tests/test_<name>_*.py`, offline:
   - Mock HTTP with `responses` (see `FakeByma` in `tests/byma_fixtures.py`) and record real responses as JSON fixtures.
   - Pin time with an injected clock (`MarketCalendar(clock=lambda: pendulum.datetime(...))`); don't monkeypatch.
   - Cover idempotent re-runs (no duplicates), incremental behaviour, empty, zero and malformed answers, and warnings (`caplog`).
   - Add one end-to-end test through the API:
     ```python
     pipeline_id = client.post("/api/pipelines", json={"name": "t", "source": "<name>", "params": {...}}).json()["id"]
     run = client.post(f"/api/pipelines/{pipeline_id}/run").json()
     assert client.get(f"/api/runs/{run['id']}").json()["status"] == "success"
     ```
   - For an external API, add `@pytest.mark.live` smoke tests (one call per endpoint), run with `make test-live`.
6. Run `make lint test`. The UI's source dropdown picks up the new key automatically.
7. Dependencies: `cd backend && uv add <pkg>` (some sources need a dlt extra, e.g. `uv add "dlt[filesystem]"`). If a dependency is untyped, add a stub under `backend/typings/`.

## Gotchas
- dlt normalizes names to snake_case, and nested lists become child tables (`<table>__<field>`).
- Load into the pipeline's `dataset` (a DuckDB schema). Don't set `dataset_name` inside the source.
- The runner passes the shared DuckDB connection to dlt. Don't create your own destination or connection.
- dlt's `incremental.last_value` already includes the `lag`; the raw cursor is in `get_state()["last_value"]`.
