"""Which tickers the Yahoo source loads: the most traded US stocks, ETFs and CEDEAR underlyings."""

from collections.abc import Sequence

import pydantic

from app.etl.sources.yahoo import models

# High-volume ETFs: broad market, size, sectors, rates, metals and miners, volatility.
DEFAULT_ETFS = (
    "SPY",
    "VOO",
    "IVV",
    "QQQ",
    "DIA",
    "IWM",
    "VTI",
    "EFA",
    "EEM",
    "EWZ",
    "ARGT",
    "XLK",
    "XLF",
    "XLE",
    "XLV",
    "XLI",
    "XLY",
    "XLP",
    "XLU",
    "XLB",
    "XLRE",
    "XLC",
    "SMH",
    "SOXX",
    "KRE",
    "XBI",
    "ARKK",
    "TLT",
    "IEF",
    "SHY",
    "HYG",
    "LQD",
    "GLD",
    "IAU",
    "SLV",
    "GDX",
    "GDXJ",
    "SIL",
    "COPX",
    "URA",
    "USO",
    "UNG",
    "DBC",
    "VXX",
    "IBIT",
)


class Member(pydantic.BaseModel):
    """A ticker in the universe; ``reasons`` says which lists put it there."""

    symbol: str
    reasons: list[str]
    quote: models.ScreenedQuote | None = None

    def is_etf(self) -> bool:
        if self.quote is not None and self.quote.quote_type:
            return self.quote.quote_type.upper() == "ETF"
        return "etf" in self.reasons


def normalize(symbol: str) -> str:
    """Yahoo's spelling: upper case, and share classes with a dash (``BRK.B`` -> ``BRK-B``)."""
    return symbol.strip().upper().replace(".", "-").replace("/", "-")


def build_universe(
    screened: Sequence[models.ScreenedQuote],
    top: int,
    etfs: Sequence[str],
    underlyings: Sequence[str],
    symbols: Sequence[str],
) -> list[Member]:
    """``top`` screened stocks by traded value, then ETFs, CEDEAR underlyings and extras."""
    members: dict[str, Member] = {}

    def add(symbol: str, reason: str, quote: models.ScreenedQuote | None = None) -> None:
        key = normalize(symbol)
        if not key:
            return
        member = members.setdefault(key, Member(symbol=key, reasons=[]))
        if reason not in member.reasons:
            member.reasons.append(reason)
        if quote is not None:
            member.quote = quote

    ranked = sorted(screened, key=lambda quote: quote.dollar_volume(), reverse=True)
    for quote in ranked[:top]:
        add(quote.symbol, "most-traded", quote)
    for symbol in etfs:
        add(symbol, "etf")
    for symbol in underlyings:
        add(symbol, "cedear")
    for symbol in symbols:
        add(symbol, "requested")
    return list(members.values())
