"""SQLite: application config and run history."""

import logging
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, MetaData, inspect, text
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def get_engine() -> Engine:
    path = get_settings().sqlite_path
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)

    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    add_missing_columns(engine)


def add_missing_columns(engine: Engine, metadata: MetaData | None = None) -> None:
    """Add columns that models gained since the SQLite file was created.

    Not a migration tool: it only handles additive changes where the new
    column is nullable or has a server default. Anything else: ``make clean``.
    """
    existing = inspect(engine)
    with engine.begin() as conn:
        for table in (metadata or SQLModel.metadata).sorted_tables:
            if not existing.has_table(table.name):
                continue
            present = {c["name"] for c in existing.get_columns(table.name)}
            for column in table.columns:
                if column.name in present:
                    continue
                if not column.nullable and column.server_default is None:
                    raise RuntimeError(
                        f"Column {table.name}.{column.name} is NOT NULL without a server "
                        "default; it can't be added automatically. Run `make clean`."
                    )
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" '
                ddl += column.type.compile(engine.dialect)
                if not column.nullable:
                    ddl += " NOT NULL"
                if column.server_default is not None:
                    ddl += f" DEFAULT '{column.server_default.arg}'"
                conn.execute(text(ddl))
                log.info("Added column %s.%s to %s", table.name, column.name, engine.url)


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
