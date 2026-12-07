"""A fake ``YahooApi`` with synthetic weekday bars, for the Yahoo source tests."""

from collections.abc import Sequence

import pendulum

from app.etl.sources import yahoo

TODAY = pendulum.date(2026, 10, 23)


def weekdays(start: pendulum.Date, end: pendulum.Date) -> list[pendulum.Date]:
    days: list[pendulum.Date] = []
    day = start
    while day <= end:
        if day.day_of_week not in (pendulum.SATURDAY, pendulum.SUNDAY):
            days.append(day)
        day = day.add(days=1)
    return days


def quote(
    symbol: str, price: float, volume: float, quote_type: str = "EQUITY"
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "longName": f"{symbol} Inc.",
        "quoteType": quote_type,
        "exchange": "NMS",
        "currency": "USD",
        "regularMarketPrice": price,
        "averageDailyVolume3Month": volume,
        "marketCap": price * volume * 100,
    }


class FakeYahoo:
    """Serves bars up to ``today`` for every symbol not in ``empty``; records the calls."""

    def __init__(self, quotes: Sequence[dict[str, object]] = ()) -> None:
        self.quotes = [yahoo.ScreenedQuote.model_validate(q) for q in quotes]
        self.today = TODAY
        self.empty: set[str] = set()
        self.failing: set[str] = set()
        self.history_calls: list[tuple[pendulum.Date, list[str]]] = []
        self.fundamental_calls: list[str] = []
        self.earnings_calls: list[str] = []

    def most_traded(self, count: int, min_market_cap: float) -> list[yahoo.ScreenedQuote]:
        return self.quotes[:count]

    def history(
        self, symbols: Sequence[str], start: pendulum.Date, end: pendulum.Date | None = None
    ) -> dict[str, list[yahoo.Candle]]:
        self.history_calls.append((start, list(symbols)))
        if self.failing & set(symbols):
            raise RuntimeError("HTTP 429 Too Many Requests")
        return {
            symbol: [
                yahoo.Candle(symbol=symbol, trade_date=day, close=100 + i, volume=1000)
                for i, day in enumerate(weekdays(start, end or self.today))
            ]
            for symbol in symbols
            if symbol not in self.empty
        }

    def fundamentals(self, symbol: str, as_of: pendulum.Date) -> yahoo.Fundamentals:
        self.fundamental_calls.append(symbol)
        if symbol in self.failing:
            raise RuntimeError("HTTP 429 Too Many Requests")
        info = {"longName": f"{symbol} Inc.", "sector": "Technology", "trailingPE": 25.0}
        return yahoo.Fundamentals.from_info(symbol, as_of, info)

    def earnings(self, symbol: str, limit: int) -> list[yahoo.EarningsEvent]:
        self.earnings_calls.append(symbol)
        return [
            yahoo.EarningsEvent(
                symbol=symbol,
                earnings_at=pendulum.datetime(2026, 10, 20, 20),
                eps_estimate=1.0,
                eps_reported=1.1,
                surprise_pct=10.0,
            )
        ]
