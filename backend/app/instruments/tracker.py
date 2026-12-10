"""My instruments: what the user holds, has traded or watches, with prices, signals,
results and the alerts on each."""

from collections.abc import Sequence
from typing import Literal

import pydantic
from pydantic_extra_types import pendulum_dt

from app import holdings, market, models, warehouse
from app.instruments import ledger, quotes

Status = Literal["held", "closed", "watching"]
PRICED_KINDS = {
    models.HoldingKind.byma: models.Market.byma,
    models.HoldingKind.us: models.Market.us,
}


class InstrumentLine(pydantic.BaseModel):
    """One row of My instruments."""

    model_config = models.READ_CONFIG

    symbol: str
    market: models.Market
    name: str | None = None
    status: Status
    note: str = ""
    currency: str
    trade_date: pendulum_dt.Date | None = pydantic.Field(None, description="Of the latest close")
    close: float | None = None
    daily_return: float | None = None
    close_usd: float | None = pydantic.Field(
        None, description="A pesos close in dollars at that day's MEP rate"
    )
    daily_return_usd: float | None = None
    trend: quotes.Trend | None = None
    above_long_average: bool | None = None
    long_average_rising: bool | None = None
    from_high: float | None = None
    signals_positive: int | None = None
    signals_neutral: int | None = None
    signals_negative: int | None = None
    quantity: float = 0
    average_cost: float | None = None
    target_price: float | None = None
    held_since: pendulum_dt.Date | None = None
    market_value: float | None = None
    market_value_usd: float | None = pydantic.Field(
        None, description="Market value in dollars (pesos lines at the MEP rate)"
    )
    unrealized: float | None = pydantic.Field(None, description="(close - average cost) x quantity")
    unrealized_return: float | None = None
    realized: float = pydantic.Field(0, description="Gains realized by sells")
    result: float | None = pydantic.Field(None, description="Realized + unrealized")
    alert_rules: int = pydantic.Field(0, description="Enabled alerts that cover the instrument")
    last_alert: models.AlertEventRead | None = None


class CurrencyTotal(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    currency: str
    cost: float = pydantic.Field(description="Average cost of what is held")
    market_value: float
    unrealized: float
    realized: float
    result: float


class Overview(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    as_of: pendulum_dt.Date | None
    signals_available: bool = pydantic.Field(
        description="analytics.indicators has the positive / neutral / negative counts"
    )
    instruments: list[InstrumentLine]
    totals: list[CurrencyTotal]
    dollar_rate: quotes.DollarRate | None = pydantic.Field(
        None, description="The latest MEP and CCL rates BYMA prices imply"
    )
    market_value_usd: float | None = pydantic.Field(
        None,
        description="Everything held, in dollars: pesos lines at the MEP rate of their close",
    )
    closed_trades: list[ledger.ClosedTrade] = pydantic.Field(description="Newest first")


class InstrumentSummary(pydantic.BaseModel):
    """The Summary tab of one instrument."""

    model_config = models.READ_CONFIG

    line: InstrumentLine
    tracked: bool = pydantic.Field(description="On My instruments")
    watched_id: int | None = pydantic.Field(None, description="Watchlist row, to remove it")
    returns: list[quotes.HorizonReturn]
    returns_usd: list[quotes.HorizonReturn] = pydantic.Field(
        default_factory=list, description="Pesos instruments only: returns in dollars (MEP)"
    )
    thesis: str = ""
    history: list[ledger.ResultPoint] = pydantic.Field(description="Result day by day")
    trades: list[models.TradeRead]
    closed_trades: list[ledger.ClosedTrade]
    rules: list[models.AlertRuleRead]
    events: list[models.AlertEventRead]
    signals_available: bool


class Tracked(pydantic.BaseModel):
    """An instrument on My instruments and where it comes from."""

    symbol: str
    market: models.Market
    holding: models.HoldingRead | None = None
    watched: models.WatchedInstrumentRead | None = None


def covers(rule: models.AlertRuleRead, symbol: str, tracked: bool) -> bool:
    if not rule.enabled or rule.condition is models.AlertCondition.strategy_failed:
        return False
    return rule.symbol == symbol if rule.symbol else tracked


class InstrumentTracker:
    def __init__(
        self,
        store: warehouse.Warehouse,
        book: holdings.Book,
        watched: Sequence[models.WatchedInstrumentRead],
        mapping: Sequence[models.CedearMapping] = (),
        rules: Sequence[models.AlertRuleRead] = (),
        events: Sequence[models.AlertEventRead] = (),
    ) -> None:
        self.quotes = quotes.Quotes(store)
        self.book = book
        self.watched = list(watched)
        self.names = {row.byma_symbol: row.name for row in mapping if row.name}
        self.rules = list(rules)
        self.events = sorted(events, key=lambda event: event.created_at, reverse=True)

    def market_of(self, symbol: str) -> models.Market:
        for holding in self.book.holdings:
            if holding.symbol == symbol and holding.kind in PRICED_KINDS:
                return PRICED_KINDS[holding.kind]
        for watched in self.watched:
            if watched.symbol == symbol:
                return watched.market
        return models.Market.byma

    def tracked(self) -> list[Tracked]:
        """Priced holdings, then traded symbols, then the watchlist; each symbol once."""
        found: dict[str, Tracked] = {}
        for holding in self.book.holdings:
            if holding.kind in PRICED_KINDS and holding.symbol not in found:
                found[holding.symbol] = Tracked(
                    symbol=holding.symbol, market=PRICED_KINDS[holding.kind], holding=holding
                )
        for trade in self.book.trades:
            if trade.symbol not in found:
                found[trade.symbol] = Tracked(
                    symbol=trade.symbol, market=self.market_of(trade.symbol)
                )
        for watched in self.watched:
            if watched.symbol in found:
                found[watched.symbol].watched = watched
            else:
                found[watched.symbol] = Tracked(
                    symbol=watched.symbol, market=watched.market, watched=watched
                )
        return list(found.values())

    def line(self, item: Tracked, tracked: bool = True) -> InstrumentLine:
        book_ledger = ledger.Ledger(item.symbol, self.book.trades)
        position = book_ledger.position()
        snapshot = self.quotes.snapshot(item.symbol, item.market)
        holding = item.holding
        quantity = holding.quantity if holding else position.quantity
        average = (
            holding.cost_price
            if holding and holding.cost_price is not None
            else position.average_cost()
        )
        status: Status = "held" if quantity > 0 else "closed" if book_ledger.trades else "watching"
        held_since = (
            market.as_date(holding.bought_on)
            if holding and holding.bought_on
            else position.opened_on
            if quantity > 0
            else None
        )
        found = InstrumentLine(
            symbol=item.symbol,
            market=item.market,
            name=self.names.get(item.symbol),
            status=status,
            note=item.watched.note if item.watched else holding.thesis if holding else "",
            currency=quotes.CURRENCIES[item.market],
            quantity=quantity,
            average_cost=average if quantity > 0 else None,
            target_price=holding.target_price if holding else None,
            held_since=held_since,
            realized=position.realized,
        )
        if snapshot is not None:
            found = found.model_copy(
                update=snapshot.model_dump(
                    include={
                        "trade_date",
                        "close",
                        "daily_return",
                        "close_usd",
                        "daily_return_usd",
                        "trend",
                        "above_long_average",
                        "long_average_rising",
                        "from_high",
                        "signals_positive",
                        "signals_neutral",
                        "signals_negative",
                    }
                )
            )
            if quantity > 0:
                found.market_value = quantity * snapshot.close
                dollar_close = (
                    snapshot.close if item.market is models.Market.us else snapshot.close_usd
                )
                if dollar_close is not None:
                    found.market_value_usd = quantity * dollar_close
                if average is not None:
                    found.unrealized = (snapshot.close - average) * quantity
                    found.unrealized_return = snapshot.close / average - 1 if average else None
        found.result = found.realized + (found.unrealized or 0)
        found.alert_rules = sum(covers(rule, item.symbol, tracked) for rule in self.rules)
        found.last_alert = next(
            (event for event in self.events if event.symbol == item.symbol), None
        )
        return found

    def lines(self) -> list[InstrumentLine]:
        return [self.line(item) for item in self.tracked()]

    def overview(self) -> Overview:
        lines = self.lines()
        totals: dict[str, CurrencyTotal] = {}
        for line in lines:
            total = totals.setdefault(
                line.currency,
                CurrencyTotal(
                    currency=line.currency,
                    cost=0,
                    market_value=0,
                    unrealized=0,
                    realized=0,
                    result=0,
                ),
            )
            if line.market_value is not None and line.average_cost is not None:
                total.cost += line.average_cost * line.quantity
                total.market_value += line.market_value
                total.unrealized += line.unrealized or 0
            total.realized += line.realized
            total.result = total.realized + total.unrealized
        symbols = {line.symbol for line in lines}
        closed = [
            trade
            for symbol in symbols
            for trade in ledger.Ledger(symbol, self.book.trades).closed()
        ]
        closed.sort(key=lambda trade: trade.trade_date, reverse=True)
        dates = [line.trade_date for line in lines if line.trade_date is not None]
        held = [line for line in lines if line.market_value is not None]
        return Overview(
            dollar_rate=self.quotes.latest_dollar_rate(),
            market_value_usd=(
                sum(line.market_value_usd or 0 for line in held)
                if held and all(line.market_value_usd is not None for line in held)
                else None
            ),
            as_of=max(dates) if dates else None,
            signals_available=self.quotes.has_signals(),
            instruments=lines,
            totals=[total for total in totals.values() if total.cost or total.realized],
            closed_trades=closed,
        )

    def find(self, symbol: str) -> Tracked | None:
        return next((item for item in self.tracked() if item.symbol == symbol), None)

    def summary(self, symbol: str, market_hint: models.Market | None = None) -> InstrumentSummary:
        item = self.find(symbol)
        tracked = item is not None
        if item is None:
            item = Tracked(symbol=symbol, market=market_hint or self.market_of(symbol))
        line = self.line(item, tracked)
        snapshot = self.quotes.snapshot(symbol, item.market)
        book_ledger = ledger.Ledger(symbol, self.book.trades)
        start = book_ledger.first_day() or (
            market.as_date(item.holding.bought_on)
            if item.holding and item.holding.bought_on
            else None
        )
        history: list[ledger.ResultPoint] = []
        if start is not None:
            closes = list(reversed(self.quotes.closes(symbol, item.market, since=start)))
            history = (
                book_ledger.history(closes)
                if book_ledger.trades
                else ledger.holding_history(item.holding, closes)
                if item.holding
                else []
            )
        return InstrumentSummary(
            line=line,
            tracked=tracked,
            watched_id=item.watched.id if item.watched else None,
            returns=snapshot.returns if snapshot else [],
            returns_usd=snapshot.returns_usd if snapshot else [],
            thesis=item.holding.thesis if item.holding else "",
            history=history,
            trades=book_ledger.trades,
            closed_trades=book_ledger.closed(),
            rules=[
                rule
                for rule in self.rules
                if rule.condition is not models.AlertCondition.strategy_failed
                and (rule.symbol == symbol or (rule.symbol is None and tracked))
            ],
            events=[event for event in self.events if event.symbol == symbol],
            signals_available=self.quotes.has_signals(),
        )
