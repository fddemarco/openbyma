"""An instrument's position and results from its trades: average cost, realized gains on
each sell, and the result day by day marked to the closes.

The average-cost method: a sell realizes (price - average cost) x quantity - fees, unless
the trade carries its own ``cost_price``. Buy fees are added to the cost. Results are in
the currency of the trades handed in (``money.Converter`` puts them all in one) and leave
dividends out.
"""

import dataclasses
from collections.abc import Sequence

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import market, models
from app.instruments import quotes


class ClosedTrade(pydantic.BaseModel):
    """A sell and what it realized."""

    model_config = models.READ_CONFIG

    symbol: str
    trade_date: pendulum_dt.Date
    quantity: float
    price: float
    cost_price: float = pydantic.Field(description="Average cost of the units sold")
    gain: float = pydantic.Field(description="(price - cost) x quantity - fees")
    gain_return: float | None = pydantic.Field(description="Gain / cost of the units sold")
    currency: models.Currency
    held_days: int | None = pydantic.Field(None, description="Since the first buy of the lot")
    gain_usd: float | None = pydantic.Field(
        None, description="The gain in dollars: the sell and its cost each at the MEP of its day"
    )


class ResultPoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: pendulum_dt.Date
    quantity: float
    value: float = pydantic.Field(description="Quantity x close")
    cost: float = pydantic.Field(description="Average cost of the units held")
    realized: float = pydantic.Field(description="Gains realized up to the day")
    result: float = pydantic.Field(description="Realized + value - cost")


@dataclasses.dataclass
class Position:
    quantity: float = 0
    cost: float = 0
    realized: float = 0
    opened_on: pendulum.Date | None = None

    def average_cost(self) -> float | None:
        return self.cost / self.quantity if self.quantity > 0 else None


class Ledger:
    """Walks one instrument's trades in date order."""

    def __init__(self, symbol: str, trades: Sequence[models.TradeRead]) -> None:
        self.symbol = symbol
        self.trades = sorted(
            (trade for trade in trades if trade.symbol == symbol),
            key=lambda trade: (trade.trade_date, trade.id),
        )

    def apply(self, position: Position, trade: models.TradeRead) -> ClosedTrade | None:
        day = market.as_date(trade.trade_date)
        if trade.side is models.TradeSide.buy:
            if position.quantity <= 0:
                position.opened_on = day
            position.quantity += trade.quantity
            position.cost += trade.quantity * trade.price + trade.fees
            return None
        average = position.average_cost()
        cost_price = trade.cost_price if trade.cost_price is not None else average
        if cost_price is None:
            cost_price = trade.price
        sold = min(trade.quantity, position.quantity) if position.quantity > 0 else 0
        gain = (trade.price - cost_price) * trade.quantity - trade.fees
        opened = (
            market.as_date(trade.bought_on) if trade.bought_on is not None else position.opened_on
        )
        if average is not None:
            position.cost -= average * sold
        position.quantity -= sold
        position.realized += gain
        if position.quantity <= 0:
            position.quantity, position.cost = 0, 0
        basis = cost_price * trade.quantity
        return ClosedTrade(
            symbol=self.symbol,
            trade_date=day,
            quantity=trade.quantity,
            price=trade.price,
            cost_price=cost_price,
            gain=gain,
            gain_return=gain / basis if basis else None,
            currency=trade.currency,
            held_days=(day - opened).in_days() if opened is not None else None,
        )

    def position(self) -> Position:
        position = Position()
        for trade in self.trades:
            self.apply(position, trade)
        return position

    def closed(self) -> list[ClosedTrade]:
        position = Position()
        return [
            closed for trade in self.trades if (closed := self.apply(position, trade)) is not None
        ]

    def first_day(self) -> pendulum.Date | None:
        return market.as_date(self.trades[0].trade_date) if self.trades else None

    def history(self, oldest_first: Sequence[quotes.Close]) -> list[ResultPoint]:
        """The result on every day with a close, from the first trade."""
        position = Position()
        pending = list(self.trades)
        points: list[ResultPoint] = []
        for row in oldest_first:
            while pending and market.as_date(pending[0].trade_date) <= row.trade_date:
                self.apply(position, pending.pop(0))
            if not points and position.quantity <= 0 and position.realized == 0:
                continue
            value = position.quantity * row.close
            points.append(
                ResultPoint(
                    trade_date=row.trade_date,
                    quantity=position.quantity,
                    value=value,
                    cost=position.cost,
                    realized=position.realized,
                    result=position.realized + value - position.cost,
                )
            )
        return points


def holding_history(
    holding: models.HoldingRead, oldest_first: Sequence[quotes.Close]
) -> list[ResultPoint]:
    """A holding entered without trades: its quantity from ``bought_on`` at ``cost_price``."""
    if holding.cost_price is None:
        return []
    start = market.as_date(holding.bought_on) if holding.bought_on else None
    cost = holding.quantity * holding.cost_price
    return [
        ResultPoint(
            trade_date=row.trade_date,
            quantity=holding.quantity,
            value=holding.quantity * row.close,
            cost=cost,
            realized=0,
            result=holding.quantity * row.close - cost,
        )
        for row in oldest_first
        if start is None or row.trade_date >= start
    ]
