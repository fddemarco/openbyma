"""Pesos and dollars at the MEP rate BYMA prices imply on each day (``marts.dollar_rates``).

A trade is converted at the MEP of its own day, so a dollar cost basis keeps what was paid
in dollars even when the peso falls later. A day without a rate (a holiday on one of the
lines, or too few pairs) takes the latest earlier one.
"""

import bisect
from collections.abc import Sequence

import pendulum

from app import market, models
from app.instruments import quotes


class Converter:
    def __init__(self, rates: Sequence[quotes.DollarRate]) -> None:
        known = sorted((rate.trade_date, rate.mep) for rate in rates if rate.mep)
        self.days = [day for day, _ in known]
        self.rates = [rate for _, rate in known]

    def rate_on(self, day: pendulum.Date | None = None) -> float | None:
        """Pesos per dollar on ``day``, or the latest rate when ``day`` is None."""
        if day is None:
            return self.rates[-1] if self.rates else None
        index = bisect.bisect_right(self.days, day)
        return self.rates[index - 1] if index else None

    def factor(
        self, source: models.Currency, target: models.Currency, day: pendulum.Date | None
    ) -> float | None:
        """What an amount in ``source`` is multiplied by to be in ``target``."""
        if source is target:
            return 1.0
        rate = self.rate_on(day)
        if rate is None:
            return None
        return 1 / rate if target is models.Currency.USD else rate

    def convert(
        self,
        amount: float,
        source: models.Currency,
        target: models.Currency,
        day: pendulum.Date | None,
    ) -> float | None:
        factor = self.factor(source, target, day)
        return amount * factor if factor is not None else None

    def trade_in(
        self, trade: models.TradeRead, currency: models.Currency
    ) -> models.TradeRead | None:
        """The trade with its price, fees and cost in ``currency``. A sell's own cost price
        is converted at the MEP of the day the lot was bought, when it says so."""
        if trade.currency is currency:
            return trade
        day = market.as_date(trade.trade_date)
        factor = self.factor(trade.currency, currency, day)
        if factor is None:
            return None
        cost_price = trade.cost_price
        if cost_price is not None:
            bought = market.as_date(trade.bought_on) if trade.bought_on is not None else day
            cost_price = self.convert(cost_price, trade.currency, currency, bought)
            if cost_price is None:
                return None
        return trade.model_copy(
            update={
                "price": trade.price * factor,
                "fees": trade.fees * factor,
                "cost_price": cost_price,
                "currency": currency,
            }
        )

    def trades_in(
        self, trades: Sequence[models.TradeRead], currency: models.Currency
    ) -> list[models.TradeRead] | None:
        """Every trade in ``currency``, or None when one of them has no rate."""
        converted = [self.trade_in(trade, currency) for trade in trades]
        if any(trade is None for trade in converted):
            return None
        return [trade for trade in converted if trade is not None]

    def holding_in(
        self, holding: models.HoldingRead, currency: models.Currency
    ) -> models.HoldingRead | None:
        """The holding with its cost price in ``currency``, at the MEP of its purchase day
        (the latest rate when the day is not known)."""
        if holding.currency is currency or holding.cost_price is None:
            return holding
        day = market.as_date(holding.bought_on) if holding.bought_on is not None else None
        cost_price = self.convert(holding.cost_price, holding.currency, currency, day)
        if cost_price is None:
            return None
        return holding.model_copy(update={"cost_price": cost_price, "currency": currency})
