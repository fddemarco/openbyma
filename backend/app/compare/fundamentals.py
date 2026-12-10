"""Yahoo fundamentals of compared tickers: the US share of a CEDEAR, ``<symbol>.BA`` otherwise."""

from collections.abc import Mapping, Sequence

from app import warehouse
from app.compare import models
from app.etl.sources import yahoo

SCHEMA, TABLE = "yahoo", "fundamentals"
LOCAL_SUFFIX = yahoo.LOCAL_SUFFIX

Unit = models.FundamentalUnit
Better = models.Better


def metric(
    key: str, label: str, unit: Unit, better: Better | None, definition: str
) -> models.FundamentalMetric:
    return models.FundamentalMetric(
        key=key, label=label, unit=unit, better=better, definition=definition
    )


METRICS = [
    metric(
        "market_cap",
        "Market cap",
        Unit.money,
        None,
        "Share price times shares outstanding, in the listing's currency.",
    ),
    metric(
        "trailing_pe",
        "P/E (trailing)",
        Unit.ratio,
        Better.less,
        "Price over the last 12 months' earnings per share. Negative or missing means losses.",
    ),
    metric(
        "forward_pe",
        "P/E (forward)",
        Unit.ratio,
        Better.less,
        "Price over the analysts' estimate of next year's earnings per share.",
    ),
    metric(
        "peg_ratio",
        "PEG",
        Unit.ratio,
        Better.less,
        "P/E divided by the expected earnings growth rate; around 1 is growth at a fair price.",
    ),
    metric(
        "price_to_book",
        "Price / book",
        Unit.ratio,
        Better.less,
        "Price over book value per share (assets minus liabilities).",
    ),
    metric(
        "price_to_sales",
        "Price / sales",
        Unit.ratio,
        Better.less,
        "Market cap over the last 12 months' revenue.",
    ),
    metric(
        "enterprise_to_ebitda",
        "EV / EBITDA",
        Unit.ratio,
        Better.less,
        "Enterprise value (market cap plus net debt) over operating earnings before "
        "depreciation; compares companies with different debt.",
    ),
    metric(
        "revenue_growth",
        "Revenue growth",
        Unit.fraction,
        Better.more,
        "Revenue of the last quarter against the same quarter a year earlier.",
    ),
    metric(
        "earnings_growth",
        "Earnings growth",
        Unit.fraction,
        Better.more,
        "Earnings of the last quarter against the same quarter a year earlier.",
    ),
    metric(
        "gross_margin",
        "Gross margin",
        Unit.fraction,
        Better.more,
        "Revenue minus the cost of what was sold, over revenue.",
    ),
    metric(
        "operating_margin",
        "Operating margin",
        Unit.fraction,
        Better.more,
        "Operating income over revenue: what the business earns before interest and taxes.",
    ),
    metric(
        "profit_margin",
        "Profit margin",
        Unit.fraction,
        Better.more,
        "Net income over revenue.",
    ),
    metric(
        "return_on_equity",
        "Return on equity",
        Unit.fraction,
        Better.more,
        "Net income over shareholders' equity.",
    ),
    metric(
        "return_on_assets",
        "Return on assets",
        Unit.fraction,
        Better.more,
        "Net income over total assets; fairer than ROE between banks and industrials.",
    ),
    metric(
        "debt_to_equity",
        "Debt / equity",
        Unit.percent,
        Better.less,
        "Total debt over shareholders' equity, in percent as Yahoo reports it.",
    ),
    metric(
        "current_ratio",
        "Current ratio",
        Unit.ratio,
        Better.more,
        "Current assets over current liabilities; under 1 can mean tight short-term cash.",
    ),
    metric(
        "dividend_yield",
        "Dividend yield",
        Unit.percent,
        Better.more,
        "Dividends of the last 12 months over the price, in percent as Yahoo reports it.",
    ),
    metric(
        "payout_ratio",
        "Payout ratio",
        Unit.fraction,
        None,
        "Share of earnings paid as dividends; above 1 pays more than it earns.",
    ),
    metric(
        "beta",
        "Beta (Yahoo)",
        Unit.ratio,
        None,
        "Yahoo's 5-year monthly beta against its home index (the S&P 500 for US shares).",
    ),
]

TEXT_COLUMNS = ("name", "sector", "industry", "currency")


def columns(store: warehouse.Warehouse) -> set[str]:
    """Columns of ``yahoo.fundamentals`` (dlt leaves out columns that were always null)."""
    if TABLE not in store.tables(SCHEMA):
        return set()
    frame = store.frame(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = :schema AND table_name = :table",
        schema=SCHEMA,
        table=TABLE,
    )
    return set(frame["column_name"].to_list())


def source_symbol(symbol: str, cedears: Mapping[str, str]) -> str:
    """Yahoo's ticker for a BYMA ticker: a CEDEAR's US share, or the Buenos Aires listing."""
    return cedears.get(symbol) or f"{symbol}{LOCAL_SUFFIX}"


def text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def number_or_none(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


class FundamentalsReader:
    def __init__(self, store: warehouse.Warehouse) -> None:
        self.store = store

    def latest(
        self, symbols: Sequence[str], cedears: Mapping[str, str]
    ) -> list[models.FundamentalSnapshot]:
        """The newest snapshot per ticker, in the order of ``symbols``; tickers without one
        are left out."""
        available = columns(self.store)
        if not symbols or not {"symbol", "as_of"} <= available:
            return []
        sources = {symbol: source_symbol(symbol, cedears) for symbol in symbols}
        wanted = [
            name for name in (*TEXT_COLUMNS, *(item.key for item in METRICS)) if name in available
        ]
        placeholders = ", ".join(f":symbol_{index}" for index in range(len(sources)))
        frame = self.store.frame(
            f"""
            WITH ranked AS (
                SELECT *, row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) AS newest
                FROM {warehouse.quote(SCHEMA, TABLE)}
                WHERE symbol IN ({placeholders})
            )
            SELECT {", ".join(["symbol", "as_of", *wanted])} FROM ranked WHERE newest = 1
            """,
            **{f"symbol_{index}": value for index, value in enumerate(sources.values())},
        )
        by_source = {row["symbol"]: row for row in frame.iter_rows(named=True)}
        return [
            snapshot(symbol, by_source[source])
            for symbol, source in sources.items()
            if source in by_source
        ]


def snapshot(symbol: str, row: dict[str, object]) -> models.FundamentalSnapshot:
    return models.FundamentalSnapshot.model_validate(
        {
            "symbol": symbol,
            "source_symbol": row["symbol"],
            "as_of": row["as_of"],
            **{name: text_or_none(row.get(name)) for name in TEXT_COLUMNS},
            "values": [
                models.MetricValue(key=item.key, value=number_or_none(row.get(item.key)))
                for item in METRICS
            ],
        }
    )
