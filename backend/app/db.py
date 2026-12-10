"""The app database: pipelines, run history, CEDEAR mapping.

SQLite in DATA_DIR by default; Postgres (Neon) when ``DATABASE_URL`` is set, so
the weekly GitHub workflow and the local app share pipelines and runs.
"""

import logging
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import DefaultClause, Engine, Enum, MetaData, inspect, text
from sqlmodel import Session, SQLModel, create_engine, select

from app import models
from app.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def get_engine() -> Engine:
    url = get_settings().app_database_url()
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # Neon suspends idle databases and drops their connections: check before use.
    return create_engine(url, pool_pre_ping=True, pool_recycle=300)


def init_db(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    models.SQLModel.metadata.create_all(engine)
    add_missing_columns(engine)
    add_missing_enum_values(engine)


DEFAULT_PIPELINES = (
    models.Pipeline(
        name="byma-candles",
        source="byma_candles",
        dataset="byma",
        params={
            "symbols": [],
            "panels": ["leading-equity", "general-equity", "cedears"],
            "resolutions": ["D"],
            "include_indices": ["M"],
            "backfill_days": 730,
        },
    ),
    models.Pipeline(
        name="yahoo-market",
        source="yahoo_market",
        dataset="yahoo",
        params={"top": 500, "years": 5, "budget_minutes": 30},
    ),
    models.Pipeline(
        name="indicators", source="indicators", dataset="analytics", params={"benchmark": "M"}
    ),
)


def seed_pipelines(session: Session) -> None:
    """Create the default pipelines that don't exist yet (by name); never touches existing ones."""
    existing = {pipeline.name for pipeline in session.exec(select(models.Pipeline)).all()}
    for default in DEFAULT_PIPELINES:
        if default.name not in existing:
            session.add(models.Pipeline.model_validate(default.model_dump(exclude={"id"})))
            log.info("Created default pipeline %r", default.name)
    session.commit()


def pipeline_by_name(session: Session, name: str) -> models.Pipeline | None:
    return session.exec(select(models.Pipeline).where(models.Pipeline.name == name)).first()


def add_missing_columns(engine: Engine, metadata: MetaData | None = None) -> None:
    """Add columns that models gained since the SQLite file was created.

    Not a migration tool: it only handles additive changes where the new
    column is nullable or has a server default. Anything else: ``make clean``.
    """
    existing = inspect(engine)
    with engine.begin() as connection:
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
                statement = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" '
                statement += column.type.compile(engine.dialect)
                if not column.nullable:
                    statement += " NOT NULL"
                default = column.server_default
                if isinstance(default, DefaultClause) and isinstance(default.arg, str):
                    statement += f" DEFAULT '{default.arg}'"
                elif default is not None:
                    raise RuntimeError(
                        f"Column {table.name}.{column.name}: only literal string server "
                        "defaults can be added automatically. Run `make clean`."
                    )
                connection.execute(text(statement))
                log.info("Added column %s.%s to %s", table.name, column.name, engine.url)


def enum_statements(metadata: MetaData) -> list[str]:
    """``ALTER TYPE`` statements that give each native enum every value its model has."""
    found: dict[str, list[str]] = {}
    for table in metadata.sorted_tables:
        for column in table.columns:
            kind = column.type
            if isinstance(kind, Enum) and kind.native_enum and kind.name:
                found[kind.name] = list(kind.enums)
    return [
        f"ALTER TYPE \"{name}\" ADD VALUE IF NOT EXISTS '{value}'"
        for name, values in found.items()
        for value in values
    ]


def add_missing_enum_values(engine: Engine, metadata: MetaData | None = None) -> None:
    """Postgres stores enum columns (alert conditions, markets) as native types that
    ``create_all`` never updates: add the values the models gained since. SQLite stores
    them as plain text."""
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        for statement in enum_statements(metadata or SQLModel.metadata):
            connection.execute(text(statement))


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
