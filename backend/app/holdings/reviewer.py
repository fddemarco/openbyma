"""Apply the investment policy to the holdings: drift, concentration, returns split into
USD and CCL, benchmark comparison, target reviews, dividend tax drag, turnover and the
disposition check. Only arithmetic on loaded prices: no forecasts.

Prices are daily closes (BYMA candles in pesos, Yahoo candles in dollars), so returns
are price returns without dividends. Peso values are turned into dollars at the median
implied CCL of the liquid CEDEARs (``cedears.SpreadBuilder``).
"""

import dataclasses
import logging
import statistics
from collections.abc import Sequence

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import cedears, market, models, warehouse
from app.holdings import policy, report, store

log = logging.getLogger(__name__)

BYMA = ("byma", "candles")
YAHOO = ("yahoo", "candles")
SMA_SHORT = 50
SMA_LONG = 200
CCL_LOOKBACK_DAYS = 7
REVIEW_WEEK_DAYS = 7


class Close(pydantic.BaseModel):
    trade_date: pendulum_dt.Date
    close: float


class Fundamentals(pydantic.BaseModel):
    symbol: str
    name: str | None = None
    sector: str | None = None
    analyst_target_price: float | None = None
    dividend_yield: float | None = None


def columns(store_: warehouse.Warehouse, schema: str, table: str) -> set[str]:
    if table not in store_.tables(schema):
        return set()
    frame = store_.frame(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = :schema AND table_name = :table",
        schema=schema,
        table=table,
    )
    return set(frame["column_name"].to_list())


def trend_of(closes: Sequence[float]) -> report.Trend | None:
    """up: close above the 50-day average, above the 200-day; down: the reverse.
    ``closes`` is newest first."""
    if len(closes) < SMA_LONG:
        return None
    short = statistics.fmean(closes[:SMA_SHORT])
    long = statistics.fmean(closes[:SMA_LONG])
    if closes[0] > short > long:
        return "up"
    if closes[0] < short < long:
        return "down"
    return "mixed"


def growth(now: float | None, then: float | None) -> float | None:
    if now is None or not then:
        return None
    return now / then - 1


def next_review(today: pendulum.Date, months: Sequence[int]) -> pendulum.Date | None:
    """First day of the current review month during its review week, else of the next one."""
    if not months:
        return None
    start = today.start_of("month")
    if today.month in months and today.day <= REVIEW_WEEK_DAYS:
        return start
    for offset in range(1, 13):
        candidate = start.add(months=offset)
        if candidate.month in months:
            return candidate
    return None


class Prices:
    """Closes, trends and Yahoo fundamentals, read through the warehouse."""

    def __init__(self, store_: warehouse.Warehouse) -> None:
        self.store = store_

    def has(self, table: tuple[str, str]) -> bool:
        return table[1] in self.store.tables(table[0])

    def filters(self, table: tuple[str, str]) -> str:
        return "resolution = 'D' AND " if table == BYMA else ""

    def close(
        self, table: tuple[str, str], symbol: str, on: pendulum.Date | None = None
    ) -> float | None:
        """The latest close, or the last one on or before ``on``."""
        if not self.has(table):
            return None
        until = "AND trade_date <= :until_day " if on else ""
        rows = self.store.rows(
            Close,
            f"SELECT trade_date, close FROM {warehouse.quote(*table)} "
            f"WHERE {self.filters(table)}symbol = :symbol AND close > 0 {until}"
            "ORDER BY trade_date DESC LIMIT 1",
            symbol=symbol,
            **({"until_day": on} if on else {}),
        )
        return rows[0].close if rows else None

    def trend(self, table: tuple[str, str], symbol: str) -> report.Trend | None:
        if not self.has(table):
            return None
        rows = self.store.rows(
            Close,
            f"SELECT trade_date, close FROM {warehouse.quote(*table)} "
            f"WHERE {self.filters(table)}symbol = :symbol AND close > 0 "
            "ORDER BY trade_date DESC LIMIT :limit",
            symbol=symbol,
            limit=SMA_LONG,
        )
        return trend_of([row.close for row in rows])

    def fundamentals(self, symbols: Sequence[str]) -> dict[str, Fundamentals]:
        available = columns(self.store, "yahoo", "fundamentals")
        if not symbols or not {"symbol", "as_of"} <= available:
            return {}
        wanted = [
            name for name in Fundamentals.model_fields if name != "symbol" and name in available
        ]
        placeholders = ", ".join(f":symbol_{i}" for i in range(len(symbols)))
        return {
            row.symbol: row
            for row in self.store.rows(
                Fundamentals,
                f"""
                WITH ranked AS (
                    SELECT *, row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) AS rn
                    FROM {warehouse.quote("yahoo", "fundamentals")}
                    WHERE symbol IN ({placeholders})
                )
                SELECT {", ".join(["symbol", *wanted])} FROM ranked WHERE rn = 1
                """,
                **{f"symbol_{i}": symbol for i, symbol in enumerate(symbols)},
            )
        }


@dataclasses.dataclass
class Valued:
    """A holding as valued, with what the portfolio-wide rules need."""

    line: report.PositionLine
    dollar: bool
    core: bool
    sector: str | None
    us_symbol: str | None


class PortfolioReviewer:
    def __init__(
        self,
        store_: warehouse.Warehouse,
        mapping: Sequence[models.CedearMapping],
        today: pendulum.Date,
    ) -> None:
        self.store = store_
        self.prices = Prices(store_)
        self.mapping = {row.byma_symbol: row for row in mapping if row.ratio}
        self.all_mapping = list(mapping)
        self.today = today
        self.spreads = cedears.SpreadBuilder(store_)
        self.ccl_cache: dict[pendulum.Date | None, float | None] = {}
        self.latest_table: cedears.SpreadTable | None = None

    def table(self) -> cedears.SpreadTable:
        if self.latest_table is None:
            self.latest_table = self.spreads.table(self.all_mapping)
        return self.latest_table

    def ccl_on(self, day: pendulum.Date | None) -> float | None:
        """Median implied CCL of the CEDEARs on ``day`` (or the last day before it), or latest."""
        if day in self.ccl_cache:
            return self.ccl_cache[day]
        found: float | None = None
        if day is None:
            found = self.table().median_ccl
        else:
            for back in range(CCL_LOOKBACK_DAYS):
                found = self.spreads.table(self.all_mapping, day.subtract(days=back)).median_ccl
                if found:
                    break
        self.ccl_cache[day] = found
        return found

    def review(self, book: store.Book, thresholds: policy.Thresholds) -> report.Review:
        spec = book.policy
        notes: list[str] = []
        ccl = self.ccl_on(None) or spec.fallback_ccl
        if not book.holdings:
            notes.append("No holdings entered yet: add them on the Holdings page.")
        valued = [self.value(holding, spec, ccl, thresholds) for holding in book.holdings]
        if any(item.line.currency is models.Currency.ARS for item in valued) and ccl is None:
            notes.append(
                "No CCL to value peso holdings: load the CEDEAR spreads or set a fallback CCL."
            )
        unpriced = [item.line.symbol for item in valued if item.line.price is None]
        if unpriced:
            notes.append(f"No price for {', '.join(unpriced)}: enter a manual price.")
        total = sum(item.line.value_usd or 0 for item in valued)
        for item in valued:
            if item.line.value_usd is not None and total > 0:
                item.line.weight = item.line.value_usd / total
        allocation = self.allocation(valued, spec, ccl, total) if total > 0 else None
        positions = sorted((item.line for item in valued), key=lambda line: -(line.value_usd or 0))
        return report.Review(
            as_of=self.today,
            notes=notes,
            allocation=allocation,
            positions=positions,
            discipline=self.discipline(book, valued, thresholds, ccl, total),
        )

    def value(
        self,
        holding: models.HoldingRead,
        spec: policy.Policy,
        ccl: float | None,
        thresholds: policy.Thresholds,
    ) -> Valued:
        symbol = holding.symbol.upper()
        cedear = self.mapping.get(symbol) if holding.kind is models.HoldingKind.byma else None
        currency = {
            models.HoldingKind.byma: models.Currency.ARS,
            models.HoldingKind.us: models.Currency.USD,
        }.get(holding.kind, holding.currency)
        us_symbol = (
            symbol
            if holding.kind is models.HoldingKind.us
            else cedear.us_symbol
            if cedear
            else None
        )
        native_table = {models.HoldingKind.byma: BYMA, models.HoldingKind.us: YAHOO}.get(
            holding.kind
        )
        price = holding.manual_price
        if price is None and native_table:
            price = self.prices.close(native_table, symbol)
        if price is None and holding.kind is models.HoldingKind.cash:
            price = 1.0
        if price is None and holding.kind is models.HoldingKind.other:
            price = holding.cost_price
        native_value = holding.quantity * price if price is not None else None
        value_usd = (
            native_value
            if currency is models.Currency.USD or native_value is None
            else native_value / ccl
            if ccl
            else None
        )
        start = market.as_date(holding.bought_on) if holding.bought_on else None
        line = report.PositionLine(
            symbol=symbol,
            name=cedear.name if cedear else None,
            kind=holding.kind,
            sleeve=holding.sleeve,
            currency=currency,
            price=price,
            value_usd=value_usd,
            weight=None,
            held_days=(self.today - start).in_days() if start else None,
            target_price=holding.target_price,
            target_hit=bool(holding.target_price and price and price >= holding.target_price),
            thesis=holding.thesis,
        )
        if holding.kind is not models.HoldingKind.cash:
            self.returns(line, holding, start, currency, us_symbol, ccl, spec.benchmark)
        if native_table:
            trend_table, trend_symbol = (YAHOO, us_symbol) if us_symbol else (native_table, symbol)
            line.trend = self.prices.trend(trend_table, trend_symbol)
        sector = holding.sector
        if us_symbol:
            facts = self.prices.fundamentals([us_symbol]).get(us_symbol)
            if facts:
                sector = sector or facts.sector
                line.name = line.name or facts.name
                self.analysts(line, facts, us_symbol, thresholds)
                self.dividends(line, facts, thresholds)
        core = symbol in spec.core or (us_symbol is not None and us_symbol in spec.core)
        return Valued(
            line=line,
            dollar=currency is models.Currency.USD or cedear is not None,
            core=core,
            sector=sector,
            us_symbol=us_symbol,
        )

    def returns(
        self,
        line: report.PositionLine,
        holding: models.HoldingRead,
        start: pendulum.Date | None,
        currency: models.Currency,
        us_symbol: str | None,
        ccl: float | None,
        benchmark: str,
    ) -> None:
        """Since purchase: from the price paid when known, else from the close that day."""
        base = holding.cost_price
        if base is None and start and holding.kind is not models.HoldingKind.other:
            table = YAHOO if holding.kind is models.HoldingKind.us else BYMA
            base = self.prices.close(table, line.symbol, start)
        native = growth(line.price, base)
        if native is None:
            return
        if currency is models.Currency.USD:
            line.usd_return = native
        else:
            line.peso_return = native
            if us_symbol and holding.kind is models.HoldingKind.byma and start:
                line.usd_return = growth(
                    self.prices.close(YAHOO, us_symbol), self.prices.close(YAHOO, us_symbol, start)
                )
            elif start:
                ccl_change = growth(ccl, self.ccl_on(start))
                if ccl_change is not None:
                    line.usd_return = (1 + native) / (1 + ccl_change) - 1
            if line.usd_return is not None:
                line.ccl_effect = (1 + native) / (1 + line.usd_return) - 1
        if start and line.usd_return is not None:
            line.benchmark_return = growth(
                self.prices.close(YAHOO, benchmark), self.prices.close(YAHOO, benchmark, start)
            )
            if line.benchmark_return is not None:
                line.excess_return = line.usd_return - line.benchmark_return

    def analysts(
        self,
        line: report.PositionLine,
        facts: Fundamentals,
        us_symbol: str,
        thresholds: policy.Thresholds,
    ) -> None:
        upside = growth(facts.analyst_target_price, self.prices.close(YAHOO, us_symbol))
        if upside is not None:
            line.consensus_upside = upside
            line.consensus_adjusted = upside - thresholds.consensus_haircut

    def dividends(
        self, line: report.PositionLine, facts: Fundamentals, thresholds: policy.Thresholds
    ) -> None:
        dividend_yield = facts.dividend_yield
        if dividend_yield is None or dividend_yield < thresholds.dividend_min_yield:
            return
        line.dividend_yield = dividend_yield
        if line.value_usd is not None:
            rate = thresholds.dividend_withholding + thresholds.dividend_local_tax
            line.dividend_tax_usd = line.value_usd * dividend_yield / 100 * rate

    def allocation(
        self,
        valued: Sequence[Valued],
        spec: policy.Policy,
        ccl: float | None,
        total: float,
    ) -> report.Allocation:
        review = next_review(self.today, spec.review_months)
        due = review is not None and review <= self.today
        by_sleeve: dict[str, float] = {}
        for item in valued:
            by_sleeve[item.line.sleeve] = by_sleeve.get(item.line.sleeve, 0) + (
                item.line.value_usd or 0
            )
        sleeves: list[report.SleeveLine] = []
        for sleeve in spec.sleeves:
            value_usd = by_sleeve.get(sleeve.key, 0)
            weight = value_usd / total
            drift = weight - sleeve.target
            outside = abs(drift) > spec.band
            sleeves.append(
                report.SleeveLine(
                    key=sleeve.key,
                    label=sleeve.label,
                    value_usd=value_usd,
                    weight=weight,
                    target=sleeve.target,
                    drift=drift,
                    outside_band=outside,
                    trade_usd=-drift * total if due and outside else None,
                )
            )
        known = {sleeve.key for sleeve in spec.sleeves}
        lowest = min(sleeves, key=lambda line: line.drift, default=None)
        return report.Allocation(
            total_usd=total,
            ccl=ccl,
            sleeves=sleeves,
            unassigned_usd=sum(value for key, value in by_sleeve.items() if key not in known),
            usd_share=sum(item.line.value_usd or 0 for item in valued if item.dollar) / total,
            usd_target=spec.usd_target,
            breaches=self.breaches(valued, spec),
            review_due=due,
            next_review=review,
            underweight=lowest.label if lowest and lowest.drift < 0 else None,
            benchmark=spec.benchmark,
            **self.portfolio_returns(valued),
        )

    def portfolio_returns(self, valued: Sequence[Valued]) -> dict[str, float | None]:
        """Value-weighted from each holding's cost in dollars (value / (1 + USD return))."""
        costs: list[tuple[float, float, float | None]] = []
        for item in valued:
            line = item.line
            if line.value_usd is None or line.usd_return is None or line.usd_return <= -1:
                continue
            costs.append(
                (line.value_usd, line.value_usd / (1 + line.usd_return), line.benchmark_return)
            )
        cost = sum(paid for _, paid, _ in costs)
        if not cost:
            return {"usd_return": None, "benchmark_return": None}
        benchmarked = [(paid, bench) for _, paid, bench in costs if bench is not None]
        benchmark_cost = sum(paid for paid, _ in benchmarked)
        return {
            "usd_return": sum(value for value, _, _ in costs) / cost - 1,
            "benchmark_return": (
                sum(paid * (1 + bench) for paid, bench in benchmarked) / benchmark_cost - 1
                if benchmark_cost
                else None
            ),
        }

    def breaches(self, valued: Sequence[Valued], spec: policy.Policy) -> list[report.CapBreach]:
        picks = [
            item
            for item in valued
            if not item.core
            and item.line.weight is not None
            and item.line.kind in (models.HoldingKind.byma, models.HoldingKind.us)
        ]
        found = [
            report.CapBreach(
                scope="position",
                name=item.line.symbol,
                weight=item.line.weight or 0,
                cap=spec.position_cap,
            )
            for item in picks
            if (item.line.weight or 0) > spec.position_cap
        ]
        sectors: dict[str, float] = {}
        for item in picks:
            if item.sector:
                sectors[item.sector] = sectors.get(item.sector, 0) + (item.line.weight or 0)
        found += [
            report.CapBreach(scope="sector", name=sector, weight=weight, cap=spec.sector_cap)
            for sector, weight in sectors.items()
            if weight > spec.sector_cap
        ]
        found.sort(key=lambda breach: -breach.weight)
        return found

    def to_usd(self, amount: float, currency: models.Currency, ccl: float | None) -> float:
        if currency is models.Currency.USD:
            return amount
        return amount / ccl if ccl else 0.0

    def discipline(
        self,
        book: store.Book,
        valued: Sequence[Valued],
        thresholds: policy.Thresholds,
        ccl: float | None,
        total: float,
    ) -> report.Discipline:
        spec = book.policy
        month_start = self.today.start_of("month")
        year_start = self.today.start_of("year")
        month_trades = [
            trade
            for trade in book.trades
            if month_start <= market.as_date(trade.trade_date) <= self.today
        ]
        month_cost = sum(
            self.to_usd(
                trade.fees or trade.quantity * trade.price * spec.trade_cost_rate,
                trade.currency,
                ccl,
            )
            for trade in month_trades
        )
        results = [
            self.to_usd(
                (trade.price - trade.cost_price) * trade.quantity - trade.fees, trade.currency, ccl
            )
            for trade in book.trades
            if trade.side is models.TradeSide.sell
            and trade.cost_price is not None
            and year_start <= market.as_date(trade.trade_date) <= self.today
        ]

        def result_of(line: report.PositionLine) -> float | None:
            return line.usd_return if line.usd_return is not None else line.peso_return

        held = [item.line for item in valued if item.line.held_days is not None]
        winner_days = [line.held_days or 0 for line in held if (result_of(line) or 0) > 0]
        median_days = int(statistics.median(winner_days)) if winner_days else None
        losers_long = [
            line.symbol
            for line in held
            if (result_of(line) or 0) < 0
            and median_days is not None
            and (line.held_days or 0) > median_days
        ]
        return report.Discipline(
            month_trades=len(month_trades),
            max_trades=spec.max_trades_per_month,
            month_cost_usd=month_cost,
            cost_budget_usd=spec.max_monthly_cost * total,
            realized_gains_usd=sum(result for result in results if result > 0),
            realized_losses_usd=sum(result for result in results if result < 0),
            realized_winners=sum(1 for result in results if result > 0),
            realized_losers=sum(1 for result in results if result < 0),
            winner_median_days=median_days,
            losers_held_long=losers_long,
            routes=self.routes(spec.planned_buys, thresholds),
        )

    def routes(
        self, planned: Sequence[str], thresholds: policy.Thresholds
    ) -> list[report.RouteCheck]:
        spreads = {spread.byma_symbol: spread for spread in self.table().spreads}
        checks: list[report.RouteCheck] = []
        for symbol in planned:
            spread = spreads.get(symbol.upper())
            checks.append(
                report.RouteCheck(
                    byma_symbol=symbol.upper(),
                    us_symbol=spread.us_symbol if spread else None,
                    gap_to_median=spread.gap_to_median if spread else None,
                    mep_gap=spread.mep_gap if spread else None,
                    expensive=bool(spread and spread.gap_to_median > thresholds.route_max_gap),
                )
            )
        return checks
