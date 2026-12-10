"""CEDEAR -> US ticker mapping, kept in the app database and editable by the user.

``CedearMapper.sync`` fills it from the warehouse: every CEDEAR BYMA lists
gets its underlying's ticker from BYMA's security profile (or a guess from the
CEDEAR ticker when BYMA has none), checked against the Yahoo universe when
loaded, and a ratio inferred from prices when both sides have candles. BYMA
publishes no ratio. Rows the user edited (``origin = manual``) are never
changed by a sync.
"""

import logging
import statistics
from collections.abc import Callable
from typing import Protocol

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

# How many recent common trading days the ratio estimate looks at, and how many it needs.
RATIO_WINDOW_DAYS = 30
MIN_RATIO_SAMPLES = 3
# Dollar lines of a CEDEAR: cable (C, dollars abroad) and MEP (D, dollars in Argentina).
DOLLAR_LINES = ("C", "D")


def guess_us_symbol(byma_symbol: str) -> str:
    return KNOWN_ALIASES.get(byma_symbol, byma_symbol.replace(".", "-"))


def yahoo_symbol(market_symbol: str) -> str:
    """BYMA writes share classes as ``BRK/B``; Yahoo as ``BRK-B``."""
    return market_symbol.strip().upper().replace("/", "-").replace(".", "-")


class Profile(Protocol):
    """What the mapper reads from BYMA's security profile (``byma.SecurityProfile``)."""

    name: str | None
    market_symbol: str | None
    origin_market: str | None


ProfileLookup = Callable[[str], Profile | None]


def round_ratio(value: float) -> float:
    """Ratios are whole numbers of CEDEARs per share, except for a few fractions."""
    return float(round(value)) if value >= 1.5 else round(value, 2)


class CedearRow(pydantic.BaseModel):
    symbol: str


class PricePair(pydantic.BaseModel):
    byma_symbol: str
    line: str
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
    """``profiles`` looks a CEDEAR up on BYMA; it is called once per CEDEAR (rows that
    already have a name are not looked up again)."""

    def __init__(
        self,
        store: warehouse.Warehouse,
        session: sqlmodel.Session,
        profiles: ProfileLookup | None = None,
    ) -> None:
        self.store, self.session, self.profiles = store, session, profiles

    def profile(self, symbol: str) -> Profile | None:
        if self.profiles is None:
            return None
        try:
            return self.profiles(symbol)
        except Exception as error:
            log.info("BYMA profile of %s failed: %s", symbol, error)
            return None

    def has(self, schema: str, table: str) -> bool:
        return table in self.store.tables(schema)

    def listed_cedears(self) -> list[str]:
        """CEDEARs in BYMA's panel, pesos line only (the ``D``/``C`` lines are the same asset).

        A ``B`` line next to a listed ticker (``AAPLB`` beside ``AAPL``; the stock
        panels have them too, ``GGALB``) is a second line of the same asset, not
        another CEDEAR: BYMA's search describes it by its ticker only. It is
        left out. ``BRKB`` stays, because no ``BRK`` is listed.
        """
        if not self.has(*BYMA_INSTRUMENTS):
            return []
        instruments = warehouse.quote(*BYMA_INSTRUMENTS)
        rows = self.store.rows(
            CedearRow,
            f"""
            SELECT DISTINCT listed.symbol FROM {instruments} AS listed
            WHERE listed.panel = :panel AND listed.currency = :currency
              AND NOT EXISTS (
                SELECT 1 FROM {instruments} AS base
                WHERE base.panel = :panel AND base.currency = :currency
                  AND base.symbol || :second_line = listed.symbol
              )
            ORDER BY listed.symbol
            """,
            panel="cedears",
            currency="ARS",
            second_line="B",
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
        """CEDEARs per share, from US close / CEDEAR dollar close on the same days.

        The cable line (``C``, dollars abroad) prices the CEDEAR at par with the
        US share, so US / C is the ratio itself. The MEP line (``D``) trades at
        the MEP-cable gap (several percent, the same for every CEDEAR), so when
        a CEDEAR has too few cable trades its US / D median is divided by that
        gap, measured on the CEDEARs that trade on both lines.
        """
        if not mapping or not (self.has(*BYMA_CANDLES) and self.has(*YAHOO_CANDLES)):
            return {}
        pairs = ", ".join(
            f"(:byma_{i}, :line_{i}_{line}, :usd_{i}_{line}, :us_{i})"
            for i in range(len(mapping))
            for line in DOLLAR_LINES
        )
        params: dict[str, object] = {}
        for i, (byma_symbol, us_symbol) in enumerate(mapping.items()):
            params |= {f"byma_{i}": byma_symbol, f"us_{i}": us_symbol}
            for line in DOLLAR_LINES:
                params |= {f"line_{i}_{line}": line, f"usd_{i}_{line}": byma_symbol + line}
        rows = self.store.rows(
            PricePair,
            f"""
            WITH pairs (byma_symbol, line, usd_symbol, us_symbol) AS (VALUES {pairs}),
            matched AS (
                SELECT pairs.byma_symbol, pairs.line, us.close AS us_close,
                    byma.close AS usd_close,
                    ROW_NUMBER() OVER (
                        PARTITION BY pairs.byma_symbol, pairs.line ORDER BY us.trade_date DESC
                    ) AS recency
                FROM pairs
                JOIN {warehouse.quote(*BYMA_CANDLES)} AS byma
                    ON byma.symbol = pairs.usd_symbol AND byma.resolution = 'D'
                JOIN {warehouse.quote(*YAHOO_CANDLES)} AS us
                    ON us.symbol = pairs.us_symbol AND us.trade_date = byma.trade_date
                WHERE byma.close > 0 AND byma.volume > 0 AND us.close > 0
            )
            SELECT byma_symbol, line, us_close, usd_close FROM matched
            WHERE recency <= :window
            """,
            window=RATIO_WINDOW_DAYS,
            **params,
        )
        samples: dict[tuple[str, str], list[float]] = {}
        for row in rows:
            samples.setdefault((row.byma_symbol, row.line), []).append(row.us_close / row.usd_close)
        raw = {
            key: statistics.median(values)
            for key, values in samples.items()
            if len(values) >= MIN_RATIO_SAMPLES
        }
        gaps = [
            raw[(symbol, "D")] / raw[(symbol, "C")]
            for symbol in mapping
            if (symbol, "C") in raw and (symbol, "D") in raw
        ]
        mep_gap = statistics.median(gaps) if gaps else 1.0
        ratios: dict[str, float] = {}
        for symbol in mapping:
            if (symbol, "C") in raw:
                ratios[symbol] = round_ratio(raw[(symbol, "C")])
            elif (symbol, "D") in raw:
                ratios[symbol] = round_ratio(raw[(symbol, "D")] / mep_gap)
        return ratios

    def existing(self) -> dict[str, models.CedearMapping]:
        rows = self.session.exec(sqlmodel.select(models.CedearMapping)).all()
        return {row.byma_symbol: row for row in rows}

    def sync(self) -> SyncReport:
        report = SyncReport()
        existing = self.existing()
        listed = self.listed_cedears()
        known_us = self.yahoo_symbols()
        rows: dict[str, models.CedearMapping] = {}
        for symbol in listed:
            row = existing.get(symbol)
            if row is not None and row.origin == models.MappingOrigin.manual:
                report.kept_manual.append(symbol)
                rows[symbol] = row
                continue
            if row is None:
                row = models.CedearMapping(byma_symbol=symbol, us_symbol=guess_us_symbol(symbol))
                report.added.append(symbol)
            before = (row.us_symbol, row.ratio)
            if row.name is None:
                profile = self.profile(symbol)
                if profile is not None and profile.market_symbol:
                    row.us_symbol = yahoo_symbol(profile.market_symbol)
                    row.name, row.exchange = profile.name, profile.origin_market
            rows[symbol] = row
            if row.id is not None and (row.us_symbol, row.ratio) != before:
                report.updated.append(symbol)
        ratios = self.estimated_ratios({s: row.us_symbol for s, row in rows.items()})
        for symbol, row in rows.items():
            if known_us is not None and row.us_symbol not in known_us:
                report.not_on_yahoo.append(symbol)
            if row.origin == models.MappingOrigin.manual:
                continue
            if symbol in ratios and row.ratio != ratios[symbol]:
                row.ratio, row.ratio_estimated = ratios[symbol], True
                if row.id is not None and symbol not in report.updated:
                    report.updated.append(symbol)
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
