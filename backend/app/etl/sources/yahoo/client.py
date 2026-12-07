"""Access to Yahoo Finance through yfinance, behind the ``YahooApi`` protocol.

yfinance is an unofficial client: Yahoo throttles it (HTTP 429), mostly from
cloud IP addresses. Callers treat every failure of one call as "skip that
ticker this run"; the loaders resume on the next run.
"""

import logging
import time
from collections.abc import Sequence
from typing import Protocol

import pendulum
import yfinance

from app.etl.sources.yahoo import models

log = logging.getLogger(__name__)

# Yahoo's screener returns at most this many rows per request.
SCREENER_PAGE = 250


class YahooApi(Protocol):
    """What the Yahoo loaders need; tests pass a fake."""

    def most_traded(self, count: int, min_market_cap: float) -> list[models.ScreenedQuote]: ...

    def history(
        self, symbols: Sequence[str], start: pendulum.Date, end: pendulum.Date | None = None
    ) -> dict[str, list[models.Candle]]: ...

    def fundamentals(self, symbol: str, as_of: pendulum.Date) -> models.Fundamentals: ...

    def earnings(self, symbol: str, limit: int) -> list[models.EarningsEvent]: ...


class YFinanceClient:
    """``YahooApi`` over yfinance, with a pause between per-ticker calls."""

    def __init__(self, delay: float = 0.3, timeout: float = 30) -> None:
        self.delay = delay
        self.timeout = timeout

    def pause(self) -> None:
        if self.delay:
            time.sleep(self.delay)

    def most_traded(self, count: int, min_market_cap: float) -> list[models.ScreenedQuote]:
        """US-listed stocks above ``min_market_cap``, the ``count`` largest by market cap.

        The screener cannot sort by traded value, so callers rank this pool by
        ``ScreenedQuote.dollar_volume`` themselves.
        """
        query = yfinance.EquityQuery(
            "and",
            [
                yfinance.EquityQuery("eq", ["region", "us"]),
                yfinance.EquityQuery("gte", ["intradaymarketcap", min_market_cap]),
            ],
        )
        quotes: list[models.ScreenedQuote] = []
        while len(quotes) < count:
            size = min(SCREENER_PAGE, count - len(quotes))
            page = yfinance.screen(
                query, offset=len(quotes), size=size, sortField="intradaymarketcap"
            )
            rows = page.get("quotes") or []
            quotes += [models.ScreenedQuote.model_validate(row) for row in rows]
            if len(rows) < size:
                break
            self.pause()
        return quotes

    def history(
        self, symbols: Sequence[str], start: pendulum.Date, end: pendulum.Date | None = None
    ) -> dict[str, list[models.Candle]]:
        """Daily bars from ``start`` through ``end`` (default: today) for each symbol, in one
        request for the whole batch."""
        frame = yfinance.download(
            list(symbols),
            start=start.isoformat(),
            end=end.add(days=1).isoformat() if end else None,
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            actions=False,
            progress=False,
            threads=True,
            timeout=self.timeout,
            multi_level_index=True,
        )
        result: dict[str, list[models.Candle]] = {}
        if frame is None or frame.empty:
            return result
        for symbol in symbols:
            try:
                records = frame[symbol].reset_index().to_dict("records")
            except KeyError:
                continue
            candles = [models.Candle.from_record(symbol, record) for record in records]
            result[symbol] = [candle for candle in candles if candle is not None]
        return result

    def fundamentals(self, symbol: str, as_of: pendulum.Date) -> models.Fundamentals:
        info = yfinance.Ticker(symbol).get_info()
        self.pause()
        if not info.get("quoteType"):
            # yfinance answers a refused request (HTTP 401, no crumb) with a near-empty dict.
            raise ValueError(f"Yahoo returned no profile for {symbol}")
        return models.Fundamentals.from_info(symbol, as_of, info)

    def earnings(self, symbol: str, limit: int) -> list[models.EarningsEvent]:
        """The last and next earnings releases (``limit`` in total, newest first)."""
        frame = yfinance.Ticker(symbol).get_earnings_dates(limit=limit)
        self.pause()
        if frame is None or frame.empty:
            return []
        events = [
            models.EarningsEvent.from_record(symbol, record)
            for record in frame.reset_index().to_dict("records")
        ]
        return [event for event in events if event is not None]
