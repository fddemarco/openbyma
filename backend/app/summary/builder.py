"""Fill the summary template from the warehouse: no text generation, only numbers and rules.

Prices are Yahoo's daily candles (``adj_close`` when loaded, so dividends and splits do
not show up as moves). Correlations and z-scores use daily log returns.
"""

import dataclasses
import logging
import math
import statistics
from collections.abc import Mapping, Sequence

import numpy as np
import numpy.typing as npt
import pendulum

from app import cedears, holdings, models, strategies, warehouse
from app.etl.sources import yahoo
from app.summary import report, template

log = logging.getLogger(__name__)

YAHOO = "yahoo"
SMA_SHORT = 50
SMA_LONG = 200
VOLATILITY_WINDOW = 100
EXTREMES_WINDOW = 250
RISING_DAYS = 20
CANDIDATES_PER_GROUP = 5


def columns(store: warehouse.Warehouse, schema: str, table: str) -> set[str]:
    """Columns of a table (dlt leaves out columns that were always null)."""
    if table not in store.tables(schema):
        return set()
    frame = store.frame(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = :schema AND table_name = :table",
        schema=schema,
        table=table,
    )
    return set(frame["column_name"].to_list())


def trend_of(close: float, sma_short: float | None, sma_long: float | None) -> report.Trend:
    if sma_short is None or sma_long is None:
        return "mixed"
    if close > sma_short > sma_long:
        return "up"
    if close < sma_short < sma_long:
        return "down"
    return "mixed"


def fraction(value: object) -> float | None:
    if isinstance(value, int | float) and math.isfinite(value):
        return float(value)
    return None


@dataclasses.dataclass
class Returns:
    """Daily log returns, one column per symbol, oldest day first, no gaps."""

    symbols: list[str]
    matrix: npt.NDArray[np.float64]

    def index(self) -> dict[str, int]:
        return {symbol: i for i, symbol in enumerate(self.symbols)}

    def correlations(self, rows: slice) -> npt.NDArray[np.float64]:
        window = self.matrix[rows]
        if window.shape[0] < 3 or window.shape[1] == 0:
            return np.zeros((window.shape[1], window.shape[1]))
        with np.errstate(invalid="ignore", divide="ignore"):
            matrix = np.corrcoef(window, rowvar=False)
        return np.nan_to_num(np.atleast_2d(matrix))


class SummaryBuilder:
    def __init__(
        self,
        store: warehouse.Warehouse,
        mapping: Sequence[models.CedearMapping],
        today: pendulum.Date,
        book: holdings.Book | None = None,
        playbook: Sequence[strategies.InvestmentStrategy] = strategies.BUILTIN,
        app_url: str | None = None,
        incubations: Mapping[str, pendulum.Date] | None = None,
        alert_events: Sequence[models.AlertEventRead] = (),
        starting_weights: Mapping[str, Mapping[str, float]] | None = None,
    ) -> None:
        self.store = store
        self.mapping = mapping
        self.today = today
        self.book = book
        self.playbook = playbook
        self.app_url = app_url.rstrip("/") if app_url else None
        self.incubations = dict(incubations or {})
        self.alert_events = list(alert_events)
        self.starting_weights = dict(starting_weights or {})

    def build(self, spec: template.Template) -> report.Summary:
        criteria = spec.criteria
        lines = self.asset_lines(criteria)
        as_of = self.latest_day()
        names = self.names()
        for line in lines.values():
            line.name = names.get(line.symbol)
        sections = []
        returns: Returns | None = None
        review: holdings.Review | None = None
        for section in spec.sections:
            if not section.enabled:
                continue
            filled = report.SectionReport(kind=section.kind, title=section.title)
            if section.kind is template.SectionKind.alerts:
                filled.alerts = self.alert_events[: section.limit]
                if not filled.alerts:
                    filled.notes.append("No alert fired this week.")
                sections.append(filled)
                continue
            if section.kind in (*template.PORTFOLIO_KINDS, template.SectionKind.strategies):
                review = review or self.review(criteria)
                if section.kind is template.SectionKind.strategies:
                    self.compare(filled, review, criteria, section.limit)
                else:
                    self.portfolio(filled, review, section.limit)
                sections.append(filled)
                continue
            if not lines and section.kind is not template.SectionKind.spreads:
                filled.notes.append("No Yahoo candles loaded yet.")
                sections.append(filled)
                continue
            if section.kind in (template.SectionKind.notable, template.SectionKind.divergence):
                returns = returns or self.returns(criteria, self.liquid(lines, criteria))
            match section.kind:
                case template.SectionKind.overview:
                    filled.assets = self.overview(lines, criteria, section.limit)
                case template.SectionKind.notable:
                    filled.groups = self.notable(lines, returns, criteria, section.limit)
                case template.SectionKind.trends:
                    filled.assets = self.trends(lines, criteria, section.limit)
                case template.SectionKind.divergence:
                    filled.divergences = self.divergences(lines, returns, criteria, section.limit)
                case template.SectionKind.earnings:
                    self.earnings(filled, lines, criteria, section.limit)
                case template.SectionKind.fundamentals:
                    movers = [
                        asset.symbol
                        for other in sections
                        for group in other.groups
                        for asset in (group.leader, *group.members)
                    ]
                    self.fundamentals(filled, lines, spec, movers, section.limit)
                case template.SectionKind.spreads:
                    filled.spreads = self.spreads(criteria, section.limit)
            if self.is_empty(filled):
                filled.notes.append("Nothing met the criteria this week.")
            sections.append(filled)
        date_text = as_of.isoformat() if as_of else self.today.isoformat()
        return report.Summary(
            as_of=as_of,
            subject=spec.subject.replace("{date}", date_text),
            intro=spec.intro,
            horizons=criteria.horizons,
            sections=sections,
            app_url=self.app_url,
        )

    def review(self, criteria: template.Criteria) -> holdings.Review:
        book = self.book or holdings.Book(policy=holdings.Policy(), holdings=[], trades=[])
        reviewer = holdings.PortfolioReviewer(self.store, self.mapping, self.today)
        return reviewer.review(book, criteria.portfolio)

    def portfolio(self, filled: report.SectionReport, review: holdings.Review, limit: int) -> None:
        """The portfolio rules: allocation and caps, holdings, and trading discipline."""
        match filled.kind:
            case template.SectionKind.allocation:
                filled.notes += review.notes
                filled.allocation = review.allocation
            case template.SectionKind.positions:
                filled.positions = review.positions[:limit]
                if not filled.positions:
                    filled.notes.append("No holdings entered yet.")
            case template.SectionKind.discipline:
                filled.discipline = review.discipline

    def compare(
        self,
        filled: report.SectionReport,
        review: holdings.Review,
        criteria: template.Criteria,
        limit: int,
    ) -> None:
        """Each strategy replayed over the last ``strategy_years`` on today's holdings, and
        the live track of every saved strategy."""
        benchmark = self.book.policy.benchmark if self.book else holdings.Policy().benchmark
        replayer = strategies.Replayer(
            strategies.Backtester(self.store, self.today),
            self.playbook,
            lambda strategy: strategies.resolve(strategy, review, self.mapping),
            benchmark=benchmark,
        )
        filled.backtests = [
            replayer.run(strategy, criteria.strategy_years)
            for strategy in list(self.playbook)[:limit]
        ]
        if not any(result.status == "ok" for result in filled.backtests):
            filled.notes.append(
                "No strategy could be replayed: " + (filled.backtests[0].reason or "no data")
                if filled.backtests
                else "No strategies defined."
            )
        incubator = strategies.Incubator(replayer, self.starting_weights)
        filled.incubations = [
            incubator.evaluate(strategy, self.incubations[strategy.key])
            for strategy in self.playbook
            if strategy.key in self.incubations and not strategy.builtin
        ]

    def trends(
        self, lines: dict[str, report.AssetLine], criteria: template.Criteria, limit: int
    ) -> list[report.AssetLine]:
        """Liquid assets above a rising 200-day average and near their 250-day high, the
        nearest to the high first (George and Hwang 2004: stocks near their 52-week high
        tend to keep outperforming). Context for a watchlist, not a signal to buy."""
        strong = [
            lines[symbol]
            for symbol in self.liquid(lines, criteria)
            if lines[symbol].above_long_average
            and lines[symbol].long_average_rising
            and lines[symbol].from_high is not None
            and (lines[symbol].from_high or 0) >= -criteria.trend_from_high
        ]
        strong.sort(key=lambda line: (-(line.from_high or 0), -(line.dollar_volume or 0)))
        return strong[:limit]

    def is_empty(self, filled: report.SectionReport) -> bool:
        spreads = filled.spreads
        return (
            not (
                filled.assets
                or filled.groups
                or filled.divergences
                or filled.recent_earnings
                or filled.upcoming_earnings
                or filled.fundamentals
                or filled.screen
                or (spreads and (spreads.cheapest or spreads.priciest))
            )
            and not filled.notes
        )

    def latest_day(self) -> pendulum.Date | None:
        if "candles" not in self.store.tables(YAHOO):
            return None
        frame = self.store.frame(
            f"SELECT max(trade_date) AS trade_date FROM {warehouse.quote(YAHOO, 'candles')}"
        )
        value = frame["trade_date"][0]
        return pendulum.Date(value.year, value.month, value.day) if value else None

    def price_column(self) -> str:
        return (
            "coalesce(adj_close, close)"
            if "adj_close" in columns(self.store, YAHOO, "candles")
            else "close"
        )

    def asset_lines(self, criteria: template.Criteria) -> dict[str, report.AssetLine]:
        """Latest close, returns over each horizon, averages and extremes for every symbol."""
        if "candles" not in self.store.tables(YAHOO):
            return {}
        horizons = criteria.horizons
        bases = ", ".join(
            f"max(CASE WHEN rn = :lag_{i} THEN price END) AS base_{i}" for i in range(len(horizons))
        )
        params: dict[str, object] = {f"lag_{i}": h + 1 for i, h in enumerate(horizons)}
        frame = self.store.frame(
            f"""
            WITH ranked AS (
                SELECT symbol, {self.price_column()} AS price, volume,
                       close * volume AS traded,
                       row_number() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
                FROM {warehouse.quote(YAHOO, "candles")}
                WHERE close > 0
            )
            SELECT symbol,
                   max(CASE WHEN rn = 1 THEN price END) AS price,
                   {bases},
                   avg(CASE WHEN rn <= :short THEN price END) AS sma_short,
                   CASE WHEN count(*) >= :long
                        THEN avg(CASE WHEN rn <= :long THEN price END) END AS sma_long,
                   CASE WHEN count(*) >= :long + :rising
                        THEN avg(CASE WHEN rn > :rising AND rn <= :long + :rising THEN price END)
                   END AS sma_long_before,
                   avg(CASE WHEN rn <= :short THEN traded END) AS dollar_volume,
                   avg(CASE WHEN rn <= 10 THEN volume END)
                       / nullif(avg(CASE WHEN rn <= :volatility THEN volume END), 0)
                       AS volume_ratio,
                   max(CASE WHEN rn <= :extremes THEN price END) AS high,
                   min(CASE WHEN rn <= :extremes THEN price END) AS low
            FROM ranked
            GROUP BY symbol
            """,
            short=SMA_SHORT,
            long=SMA_LONG,
            rising=RISING_DAYS,
            volatility=VOLATILITY_WINDOW,
            extremes=EXTREMES_WINDOW,
            **params,
        )
        lines: dict[str, report.AssetLine] = {}
        for row in frame.iter_rows(named=True):
            price = fraction(row["price"])
            if not price:
                continue
            bases_found = [fraction(row[f"base_{i}"]) for i in range(len(horizons))]
            high, low = fraction(row["high"]), fraction(row["low"])
            sma_long, before = fraction(row["sma_long"]), fraction(row["sma_long_before"])
            lines[row["symbol"]] = report.AssetLine(
                symbol=row["symbol"],
                close=price,
                returns=[price / base - 1 if base else None for base in bases_found],
                trend=trend_of(price, fraction(row["sma_short"]), fraction(row["sma_long"])),
                dollar_volume=fraction(row["dollar_volume"]),
                volume_ratio=fraction(row["volume_ratio"]),
                from_high=price / high - 1 if high else None,
                from_low=price / low - 1 if low else None,
                above_long_average=price > sma_long if sma_long else None,
                long_average_rising=sma_long > before if sma_long and before else None,
            )
        return lines

    def names(self) -> dict[str, str]:
        """Company names from the newest fundamentals, else from the instruments list."""
        names: dict[str, str] = {}
        for table, order in (("instruments", "symbol"), ("fundamentals", "as_of")):
            if "name" not in columns(self.store, YAHOO, table):
                continue
            frame = self.store.frame(
                f"SELECT symbol, name FROM {warehouse.quote(YAHOO, table)} "
                f"WHERE name IS NOT NULL ORDER BY {order}"
            )
            names |= dict(zip(frame["symbol"].to_list(), frame["name"].to_list(), strict=True))
        return names

    def etfs(self) -> set[str]:
        found = set(yahoo.DEFAULT_ETFS)
        for table in ("instruments", "fundamentals"):
            if "quote_type" in columns(self.store, YAHOO, table):
                frame = self.store.frame(
                    f"SELECT DISTINCT symbol FROM {warehouse.quote(YAHOO, table)} "
                    "WHERE quote_type = 'ETF'"
                )
                found |= set(frame["symbol"].to_list())
        return found

    def liquid(self, lines: dict[str, report.AssetLine], criteria: template.Criteria) -> list[str]:
        return [
            symbol
            for symbol, line in lines.items()
            if (line.dollar_volume or 0) >= criteria.min_dollar_volume
        ]

    def returns(self, criteria: template.Criteria, symbols: Sequence[str]) -> Returns:
        """Log returns over the last days the analysis needs, for symbols with no gaps."""
        days = max(
            criteria.correlation_window + criteria.divergence_horizon,
            VOLATILITY_WINDOW + criteria.notable_horizon,
        )
        if not symbols:
            return Returns(symbols=[], matrix=np.zeros((0, 0)))
        placeholders = ", ".join(f":symbol_{i}" for i in range(len(symbols)))
        frame = self.store.frame(
            f"""
            WITH dated AS (
                SELECT symbol, trade_date, {self.price_column()} AS price,
                       dense_rank() OVER (ORDER BY trade_date DESC) AS day_rank
                FROM {warehouse.quote(YAHOO, "candles")}
                WHERE close > 0 AND symbol IN ({placeholders})
            )
            SELECT symbol, trade_date, price FROM dated
            WHERE day_rank <= :days
            ORDER BY trade_date
            """,
            days=days + 1,
            **{f"symbol_{i}": symbol for i, symbol in enumerate(symbols)},
        )
        if frame.is_empty():
            return Returns(symbols=[], matrix=np.zeros((0, 0)))
        wide = frame.pivot(on="symbol", index="trade_date", values="price").sort("trade_date")
        complete = [column for column in wide.columns[1:] if wide[column].null_count() == 0]
        prices = wide.select(complete).to_numpy().astype(np.float64)
        if prices.shape[0] < 2:
            return Returns(symbols=[], matrix=np.zeros((0, 0)))
        return Returns(symbols=complete, matrix=np.diff(np.log(prices), axis=0))

    def overview(
        self,
        lines: dict[str, report.AssetLine],
        criteria: template.Criteria,
        limit: int,
    ) -> list[report.AssetLine]:
        assets = [lines[symbol] for symbol in criteria.benchmarks if symbol in lines]
        merval = self.merval(criteria)
        return (assets + ([merval] if merval else []))[:limit]

    def merval(self, criteria: template.Criteria) -> report.AssetLine | None:
        """The S&P Merval in pesos (BYMA index ``M``), for context next to the US."""
        if "index_candles" not in self.store.tables("byma"):
            return None
        frame = self.store.frame(
            f"""
            SELECT close FROM {warehouse.quote("byma", "index_candles")}
            WHERE symbol = 'M' AND resolution = 'D' AND close > 0
            ORDER BY trade_date DESC
            LIMIT :limit
            """,
            limit=max([*criteria.horizons, SMA_LONG]) + 1,
        )
        closes = frame["close"].to_list()
        if not closes:
            return None
        latest = closes[0]
        return report.AssetLine(
            symbol="MERVAL",
            name="S&P Merval (pesos)",
            close=latest,
            returns=[
                latest / closes[h] - 1 if h < len(closes) else None for h in criteria.horizons
            ],
            trend=trend_of(
                latest,
                statistics.fmean(closes[:SMA_SHORT]) if len(closes) >= SMA_SHORT else None,
                statistics.fmean(closes[:SMA_LONG]) if len(closes) >= SMA_LONG else None,
            ),
            currency="ARS",
        )

    def move_scores(self, returns: Returns, horizon: int) -> dict[str, float]:
        """Return over ``horizon`` days in standard deviations of the days before it."""
        if returns.matrix.shape[0] <= horizon + 2:
            return {}
        recent = returns.matrix[-horizon:].sum(axis=0)
        history = returns.matrix[-(horizon + VOLATILITY_WINDOW) : -horizon]
        spread = history.std(axis=0, ddof=1) * math.sqrt(horizon)
        return {
            symbol: float(recent[i] / spread[i])
            for i, symbol in enumerate(returns.symbols)
            if spread[i] > 0
        }

    def notable(
        self,
        lines: dict[str, report.AssetLine],
        returns: Returns | None,
        criteria: template.Criteria,
        limit: int,
    ) -> list[report.AssetGroup]:
        returns = returns or Returns(symbols=[], matrix=np.zeros((0, 0)))
        scores = self.move_scores(returns, criteria.notable_horizon)
        etfs = self.etfs()
        candidates = [
            symbol
            for symbol in self.liquid(lines, criteria)
            if (criteria.include_etfs or symbol not in etfs) and symbol not in criteria.benchmarks
        ]
        for symbol in candidates:
            lines[symbol].move_z = scores.get(symbol)

        def score(symbol: str) -> float:
            line = lines[symbol]
            if criteria.notable_by == "volume":
                return line.volume_ratio or 0
            if criteria.notable_by == "breakout":
                return -min(-(line.from_high or -1), line.from_low or 1)
            return abs(line.move_z or 0)

        ranked = sorted(candidates, key=score, reverse=True)[: limit * CANDIDATES_PER_GROUP]
        correlations = returns.correlations(slice(-criteria.correlation_window, None))
        index = returns.index()
        groups: list[report.AssetGroup] = []
        for symbol in ranked:
            home = next(
                (
                    group
                    for group in groups
                    if symbol in index
                    and group.leader.symbol in index
                    and correlations[index[symbol], index[group.leader.symbol]]
                    >= criteria.group_correlation
                ),
                None,
            )
            if home is not None:
                home.members.append(lines[symbol])
            elif len(groups) < limit:
                groups.append(report.AssetGroup(leader=lines[symbol]))
        return groups

    def divergences(
        self,
        lines: dict[str, report.AssetLine],
        returns: Returns | None,
        criteria: template.Criteria,
        limit: int,
    ) -> list[report.Divergence]:
        horizon = criteria.divergence_horizon
        if returns is None or returns.matrix.shape[0] < horizon + 20:
            return []
        before = slice(-(horizon + criteria.correlation_window), -horizon)
        correlations = returns.correlations(before)
        history = returns.matrix[before]
        recent = returns.matrix[-horizon:].sum(axis=0)
        found: list[report.Divergence] = []
        count = len(returns.symbols)
        upper = np.triu(np.ones((count, count), dtype=bool), k=1)
        eligible = (
            upper
            & (correlations >= criteria.divergence_correlation)
            & (correlations < criteria.divergence_max_correlation)
        )
        for first, second in zip(*np.nonzero(eligible), strict=True):
            spread = history[:, first] - history[:, second]
            deviation = spread.std(ddof=1) * math.sqrt(horizon)
            if deviation <= 0:
                continue
            gap = recent[first] - recent[second]
            z_score = gap / deviation
            if abs(z_score) < criteria.divergence_min_z:
                continue
            leader, laggard = (first, second) if gap > 0 else (second, first)
            found.append(
                report.Divergence(
                    leader=returns.symbols[leader],
                    laggard=returns.symbols[laggard],
                    leader_name=lines[returns.symbols[leader]].name,
                    laggard_name=lines[returns.symbols[laggard]].name,
                    correlation=float(correlations[first, second]),
                    leader_return=math.expm1(recent[leader]),
                    laggard_return=math.expm1(recent[laggard]),
                    z_score=abs(float(z_score)),
                )
            )
        found.sort(key=lambda divergence: divergence.z_score, reverse=True)
        picked: list[report.Divergence] = []
        seen: set[str] = set()
        for divergence in found:
            if divergence.leader in seen or divergence.laggard in seen:
                continue
            seen |= {divergence.leader, divergence.laggard}
            picked.append(divergence)
            if len(picked) == limit:
                break
        return picked

    def earnings(
        self,
        filled: report.SectionReport,
        lines: dict[str, report.AssetLine],
        criteria: template.Criteria,
        limit: int,
    ) -> None:
        available = columns(self.store, YAHOO, "earnings")
        if not available:
            filled.notes.append("No earnings loaded yet (Yahoo's earnings calendar).")
            return
        liquid = set(self.liquid(lines, criteria))
        optional = [
            name for name in ("eps_estimate", "eps_reported", "surprise_pct") if name in available
        ]
        selected = ", ".join(["symbol", "earnings_at", *optional])
        start = self.today.subtract(days=criteria.earnings_lookback_days)
        end = self.today.add(days=criteria.earnings_ahead_days + 1)
        rows = self.store.rows(
            report.EarningsLine,
            f"SELECT {selected} FROM {warehouse.quote(YAHOO, 'earnings')} "
            "WHERE earnings_at >= :start AND earnings_at < :end ORDER BY earnings_at",
            start=pendulum.datetime(start.year, start.month, start.day),
            end=pendulum.datetime(end.year, end.month, end.day),
        )
        now = pendulum.datetime(self.today.year, self.today.month, self.today.day)
        rows = [row for row in rows if row.symbol in liquid]
        for row in rows:
            row.name = lines[row.symbol].name
        recent = [row for row in rows if row.earnings_at < now and row.eps_reported is not None]
        recent.sort(key=lambda row: abs(row.surprise_pct or 0), reverse=True)
        upcoming = [row for row in rows if row.earnings_at >= now]
        upcoming.sort(key=lambda row: -(lines[row.symbol].dollar_volume or 0))
        filled.recent_earnings = recent[:limit]
        filled.upcoming_earnings = upcoming[:limit]

    def fundamentals(
        self,
        filled: report.SectionReport,
        lines: dict[str, report.AssetLine],
        spec: template.Template,
        leaders: Sequence[str],
        limit: int,
    ) -> None:
        available = columns(self.store, YAHOO, "fundamentals")
        if not available:
            filled.notes.append("No fundamentals loaded yet (Yahoo's company profiles).")
            return
        frame = self.store.frame(
            f"""
            WITH ranked AS (
                SELECT *, row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) AS rn
                FROM {warehouse.quote(YAHOO, "fundamentals")}
            )
            SELECT * FROM ranked WHERE rn = 1
            """
        )
        etfs = self.etfs()
        evaluated: dict[str, report.FundamentalLine] = {}
        for row in frame.iter_rows(named=True):
            symbol = row["symbol"]
            if symbol in etfs or row.get("quote_type") == "ETF" or symbol not in lines:
                continue
            evaluated[symbol] = self.evaluate(row, spec.profiles, lines[symbol].trend)
        filled.fundamentals = [evaluated[symbol] for symbol in leaders if symbol in evaluated]
        liquid = set(self.liquid(lines, spec.criteria))
        screen = [
            line
            for symbol, line in evaluated.items()
            if symbol in liquid
            and line.known
            and line.passed == line.known
            and line.known >= len(line.checks) - 1
            and line.trend == "up"
        ]
        screen.sort(key=lambda line: -(lines[line.symbol].dollar_volume or 0))
        filled.screen = screen[:limit]

    def evaluate(
        self,
        row: dict[str, object],
        profiles: list[template.Profile],
        trend: report.Trend,
    ) -> report.FundamentalLine:
        sector = row.get("sector")
        industry = row.get("industry")
        profile = template.profile_for(
            profiles,
            sector if isinstance(sector, str) else None,
            industry if isinstance(industry, str) else None,
            fraction(row.get("revenue_growth")),
        )
        checks: list[report.CheckResult] = []
        for threshold in profile.checks if profile else []:
            value = fraction(row.get(threshold.metric))
            passed = (
                None
                if value is None
                else value <= threshold.value
                if threshold.comparison == "max"
                else value >= threshold.value
            )
            # A negative P/E or PEG means losses, which no "at most" check should pass.
            if passed and threshold.comparison == "max" and value is not None and value < 0:
                passed = False
            checks.append(
                report.CheckResult(
                    metric=threshold.metric,
                    comparison=threshold.comparison,
                    threshold=threshold.value,
                    value=value,
                    passed=passed,
                )
            )
        name = row.get("name")
        return report.FundamentalLine(
            symbol=str(row["symbol"]),
            name=name if isinstance(name, str) else None,
            sector=sector if isinstance(sector, str) else None,
            profile=profile.label if profile else None,
            checks=checks,
            passed=sum(1 for result in checks if result.passed),
            known=sum(1 for result in checks if result.passed is not None),
            trend=trend,
        )

    def spreads(self, criteria: template.Criteria, limit: int) -> report.SpreadsBlock:
        table = cedears.SpreadBuilder(self.store).table(self.mapping)
        liquid = [
            spread
            for spread in table.spreads
            if spread.ars_turnover >= criteria.spread_min_turnover
        ]
        half = min(limit, math.ceil(len(liquid) / 2))
        cheapest = liquid[:half]
        priciest = list(reversed(liquid[half:]))[:limit]
        return report.SpreadsBlock(
            trade_date=table.trade_date,
            median_ccl=table.median_ccl,
            cheapest=cheapest,
            priciest=priciest,
        )
