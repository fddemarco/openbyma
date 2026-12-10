---
name: add-endpoint
description: Add or change a FastAPI endpoint (route, models, tests) and regenerate the frontend's typed API client. Use for any backend API change.
---

# Add an API endpoint

Follow the root `CLAUDE.md` engineering conventions. First pick the app: the **admin app** (`app/admin_api`) for loads, the warehouse and shared configuration; the **user app** (`app/user_api`) for anything a user reads or saves. `app/admin_api/routers/calendar.py` is the reference for a read endpoint over the warehouse; `app/user_api/routers/holdings.py` for a user's own data.

1. **Models**
   - SQLite-backed resources go in `backend/app/models.py`: `<Name>Base(SQLModel)`, `<Name>(Base, table=True)` with an `id` primary key, `<Name>Create`, `<Name>Update` (all optional fields), and `<Name>Read` with `model_config = SQLMODEL_READ_CONFIG` and `id: int`.
   - Non-persisted responses are pydantic models next to the router, with `model_config = READ_CONFIG`.
   - API field types stay stdlib (`date`, `datetime`); convert to pendulum inside (`app.market.as_date`).
   - A table of a user's data gets `user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)` and its name in `models.OWNED_TABLES`; keys unique per user use a `(user_id, key)` unique index in `__table_args__`.
2. **Router** `backend/app/admin_api/routers/<name>.py` or `backend/app/user_api/routers/<name>.py`:
   ```python
   router = APIRouter(prefix="/<name>", tags=["<name>"])

   @router.get("")
   def list_<name>(session: Session = Depends(get_session)) -> list[<Name>Read]:
       return [<Name>Read.model_validate(row) for row in session.exec(select(<Name>)).all()]
   ```
   - Annotate every return type (the OpenAPI schema and the TS types come from it) and return Read models explicitly.
   - Use sync `def`. Use `HTTPException(404, "...")` for missing rows. Order by columns with `col(Model.id)`.
   - Warehouse data: `from app import warehouse`, inject `store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse)`, then `store.rows(RowModel, sql, **params)`. Write portable SQL with named `:params`, `information_schema` for the catalog and `warehouse.quote(schema, table)` for identifiers.
   - User routes take `user_id: int = fastapi.Depends(access.current_user_id)` (`from app.user_api import access`), pass it to the store, filter every query by it, and look rows up by id with `db.owned(session, Model, row_id, user_id)` so another user's row is a 404. Admin routes need nothing: the app's router already requires an admin.
   - Imports are Google style and absolute: `import fastapi`, `import pydantic`, `from app import models` (see "Imports" in the root CLAUDE.md). `app/user_api/routers/indicators.py` is an example. Put ranking, filtering and aggregation in SQL, not in Python.
   - Non-trivial logic goes in a class the route instantiates (like `CalendarBuilder`), so the route stays thin and the logic is testable.
   - Anything time-dependent takes a `MarketClock` dependency (`get_market`).
3. **Mount**: add the module to `ROUTERS` in `backend/app/admin_api/__init__.py` or `backend/app/user_api/__init__.py`, if it's new.
4. **Test** `backend/tests/test_<name>.py` with the `client` fixture (both apps, as the local user). For user data, also show that a second user can't see or change it (the `two_users` fixture in `tests/test_users.py`). Cover the happy path, empty data, 404 and validation errors, and boundaries such as timezone day edges. Swap dependencies with `client.app.dependency_overrides`, not monkeypatching.
5. **Regenerate types**: `make gen-api` (updates `frontend/src/{admin,user}/api/schema.d.ts`). Add short aliases in that app's `api/client.ts` if useful, e.g. `export type Foo = Schemas["FooRead"]`.
6. Run `make lint test`. Frontend typecheck errors usually mean callers need updating to the new schema.

New nullable or `server_default` columns on existing SQLite tables are added by `init_db()`; other schema changes need `make clean`.
