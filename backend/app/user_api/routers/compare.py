"""Several tickers side by side: merged price and indicator lines, fundamentals, pairs."""

import fastapi
import pendulum
import sqlmodel

from app import compare, db, market, models, warehouse

router = fastapi.APIRouter(prefix="/compare", tags=["compare"])

DAYS = fastapi.Query(365, ge=20, le=3650, description="Calendar days back from today")


def get_today() -> pendulum.Date:
    """Today in Buenos Aires; tests override this dependency to pin it."""
    return market.BYMA.today()


def clean(symbols: list[str]) -> list[str]:
    """Upper-cased, without blanks or repeats, at most ``MAX_SYMBOLS``."""
    cleaned = list(dict.fromkeys(symbol.strip().upper() for symbol in symbols if symbol.strip()))
    if not cleaned:
        raise fastapi.HTTPException(422, "Pick at least one ticker")
    if len(cleaned) > compare.MAX_SYMBOLS:
        raise fastapi.HTTPException(422, f"Compare at most {compare.MAX_SYMBOLS} tickers")
    return cleaned


def cedear_underlyings(session: sqlmodel.Session) -> dict[str, str]:
    """BYMA CEDEAR -> its US ticker, from the mapping table."""
    rows = session.exec(sqlmodel.select(models.CedearMapping)).all()
    return {row.byma_symbol: row.us_symbol for row in rows}


@router.get("")
def compare_tickers(
    symbols: list[str] = fastapi.Query(..., description="Up to 6 BYMA tickers"),
    settlement: str = "24HS",
    days: int = DAYS,
    currency: compare.PriceCurrency = compare.PriceCurrency.ars,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> compare.TickerComparison:
    """Prices rebased to 100 on the first shared day, the latest indicators, return
    correlations and Yahoo fundamentals of every ticker."""
    builder = compare.CompareBuilder(store)
    return builder.compare(
        clean(symbols),
        settlement,
        today.subtract(days=days),
        currency,
        cedear_underlyings(session),
    )


@router.get("/indicator")
def compare_indicator(
    column: str,
    symbols: list[str] = fastapi.Query(..., description="Up to 6 BYMA tickers"),
    settlement: str = "24HS",
    days: int = DAYS,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> compare.IndicatorLines:
    """One indicator column for every ticker (only columns without a price or volume unit)."""
    builder = compare.CompareBuilder(store)
    try:
        return builder.indicator(clean(symbols), settlement, today.subtract(days=days), column)
    except compare.UnknownColumnError:
        raise fastapi.HTTPException(
            422, f"{column} can't be compared across tickers (unknown, or in price units)"
        ) from None


@router.get("/pair")
def compare_pair(
    first: str,
    second: str,
    settlement: str = "24HS",
    days: int = DAYS,
    currency: compare.PriceCurrency = compare.PriceCurrency.ars,
    window: int = fastapi.Query(compare.DEFAULT_WINDOW, ge=5, le=250),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> compare.PairAnalysis:
    """Ratio of the first ticker to the second with rolling bands and z-score, rolling
    correlation and beta, and whole-period fits (hedge ratio, cointegration, half-life)."""
    first, second = first.strip().upper(), second.strip().upper()
    if first == second:
        raise fastapi.HTTPException(422, "Pick two different tickers")
    builder = compare.CompareBuilder(store)
    return builder.pair(first, second, settlement, today.subtract(days=days), currency, window)
