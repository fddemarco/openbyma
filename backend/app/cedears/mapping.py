"""CEDEAR -> US ticker mapping, kept in the app database and editable by the user.

``CedearMapper.sync`` fills it from the warehouse: every CEDEAR BYMA lists
gets a guessed Yahoo ticker, checked against the Yahoo universe when loaded,
and a ratio inferred from prices when both sides have candles. Rows the user
edited (``origin = manual``) are never changed by a sync.
"""

import logging
import statistics

import pydantic
import sqlmodel

from app import models, warehouse

log = logging.getLogger(__name__)

BYMA_INSTRUMENTS = ("byma", "instruments")
BYMA_CANDLES = ("byma", "candles")
YAHOO_INSTRUMENTS = ("yahoo", "instruments")
YAHOO_CANDLES = ("yahoo", "candles")

# BYMA tickers that differ from the US one (beyond the share-class dot or dash).
KNOWN_ALIASES = {
    "BRKB": "BRK-B",
}

# How many recent common trading days the ratio estimate looks at.
RATIO_WINDOW_DAYS = 30


def guess_us_symbol(byma_symbol: str) -> str:
    return KNOWN_ALIASES.get(byma_symbol, byma_symbol.replace(".", "-"))


def round_ratio(value: float) -> float:
    """Ratios are whole numbers of CEDEARs per share, except for a few fractions."""
    return float(round(value)) if value >= 1.5 else round(value, 2)


class CedearRow(pydantic.BaseModel):
    symbol: str


class PricePair(pydantic.BaseModel):
    byma_symbol: str
    us_close: float
    usd_close: float


class SyncReport(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    added: list[str] = pydantic.Field(default_factory=list)
    updated: list[str] = pydantic.Field(default_factory=list)
    kept_manual: list[str] = pydantic.Field(default_factory=list)
    not_on_yahoo: list[str] = pydantic.Field(
        default_factory=list,
        description="Guessed US tickers missing from the Yahoo universe: check them by hand",
    )


class CedearMapper:
    def __init__(self, store: warehouse.Warehouse, session: sqlmodel.Session) -> None:
        self.store, self.session = store, session

    def has(self, schema: str, table: str) -> bool:
        return table in self.store.tables(schema)

    def listed_cedears(self) -> list[str]:
        """CEDEARs in BYMA's panel, pesos line only (the ``D``/``C`` lines are the same asset)."""
        if not self.has(*BYMA_INSTRUMENTS):
            return []
        rows = self.store.rows(
            CedearRow,
            f"SELECT DISTINCT symbol FROM {warehouse.quote(*BYMA_INSTRUMENTS)} "
            "WHERE panel = :panel AND currency = :currency ORDER BY symbol",
            panel="cedears",
            currency="ARS",
        )
        return [row.symbol for row in rows]

    def yahoo_symbols(self) -> set[str] | None:
        if not self.has(*YAHOO_INSTRUMENTS):
            return None
        rows = self.store.rows(
            CedearRow, f"SELECT symbol FROM {warehouse.quote(*YAHOO_INSTRUMENTS)}"
        )
        return {row.symbol for row in rows}

    def estimated_ratios(self, mapping: dict[str, str]) -> dict[str, float]:
        """US close / CEDEAR dollar-line (``D``) close, median over recent common days."""
        if not mapping or not (self.has(*BYMA_CANDLES) and self.has(*YAHOO_CANDLES)):
            return {}
        pairs = ", ".join(f"(:byma_{i}, :usd_{i}, :us_{i})" for i in range(len(mapping)))
        params: dict[str, object] = {}
        for i, (byma_symbol, us_symbol) in enumerate(mapping.items()):
            params |= {
                f"byma_{i}": byma_symbol,
                f"usd_{i}": byma_symbol + "D",
                f"us_{i}": us_symbol,
            }
        rows = self.store.rows(
            PricePair,
            f"""
            WITH pairs (byma_symbol, usd_symbol, us_symbol) AS (VALUES {pairs}),
            matched AS (
                SELECT pairs.byma_symbol, us.close AS us_close, byma.close AS usd_close,
                    ROW_NUMBER() OVER (
                        PARTITION BY pairs.byma_symbol ORDER BY us.trade_date DESC
                    ) AS recency
                FROM pairs
                JOIN {warehouse.quote(*BYMA_CANDLES)} AS byma
                    ON byma.symbol = pairs.usd_symbol AND byma.resolution = 'D'
                JOIN {warehouse.quote(*YAHOO_CANDLES)} AS us
                    ON us.symbol = pairs.us_symbol AND us.trade_date = byma.trade_date
                WHERE byma.close > 0 AND byma.volume > 0 AND us.close > 0
            )
            SELECT byma_symbol, us_close, usd_close FROM matched
            WHERE recency <= :window
            """,
            window=RATIO_WINDOW_DAYS,
            **params,
        )
        samples: dict[str, list[float]] = {}
        for row in rows:
            samples.setdefault(row.byma_symbol, []).append(row.us_close / row.usd_close)
        return {
            symbol: round_ratio(statistics.median(values)) for symbol, values in samples.items()
        }

    def existing(self) -> dict[str, models.CedearMapping]:
        rows = self.session.exec(sqlmodel.select(models.CedearMapping)).all()
        return {row.byma_symbol: row for row in rows}

    def sync(self) -> SyncReport:
        report = SyncReport()
        existing = self.existing()
        listed = self.listed_cedears()
        known_us = self.yahoo_symbols()
        guesses = {
            symbol: existing[symbol].us_symbol
            if symbol in existing and existing[symbol].origin == models.MappingOrigin.manual
            else guess_us_symbol(symbol)
            for symbol in listed
        }
        ratios = self.estimated_ratios(guesses)
        for symbol in listed:
            row = existing.get(symbol)
            if known_us is not None and guesses[symbol] not in known_us:
                report.not_on_yahoo.append(symbol)
            if row is not None and row.origin == models.MappingOrigin.manual:
                report.kept_manual.append(symbol)
                continue
            if row is None:
                row = models.CedearMapping(byma_symbol=symbol, us_symbol=guesses[symbol])
                report.added.append(symbol)
            elif row.us_symbol != guesses[symbol] or (
                symbol in ratios and row.ratio != ratios[symbol]
            ):
                report.updated.append(symbol)
            row.us_symbol = guesses[symbol]
            if symbol in ratios:
                row.ratio, row.ratio_estimated = ratios[symbol], True
            row.updated_at = models.utcnow()
            self.session.add(row)
        self.session.commit()
        log.info(
            "CEDEAR mapping: %d added, %d updated, %d manual kept, %d not on Yahoo",
            len(report.added),
            len(report.updated),
            len(report.kept_manual),
            len(report.not_on_yahoo),
        )
        return report


def mapped_us_symbols(session: sqlmodel.Session) -> list[str]:
    rows = session.exec(sqlmodel.select(models.CedearMapping)).all()
    return sorted({row.us_symbol for row in rows})
