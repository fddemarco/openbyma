"""Statistics of a replayed equity curve: risk-first metrics, the comparison with a
benchmark, bootstrap ranges and the deflated Sharpe ratio.

Risk comes first because it is what carries over: across 888 Quantopian algorithms,
backtest volatility and drawdown predicted live results while backtest Sharpe ratios
hardly did (Wiecki et al. 2016).
"""

import math
import statistics
from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import pendulum
import pydantic

from app import models

Floats = npt.NDArray[np.float64]

TRADING_DAYS = 252
MIN_VOLATILITY = 1e-9
EULER_GAMMA = 0.5772156649015329
NORMAL = statistics.NormalDist()

BOOTSTRAP_PATHS = 500
BLOCK_DAYS = 20
HORIZON_YEARS = 10
MIN_BOOTSTRAP_DAYS = 120
SHORT_HISTORY_DAYS = 3 * TRADING_DAYS
DRAWDOWN_THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5)
LOW, HIGH = 5, 95


class BacktestMetrics(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    total_return: float
    annual_return: float
    volatility: float = pydantic.Field(description="Annualized, of daily returns")
    max_drawdown: float = pydantic.Field(description="Largest fall from a previous high (<= 0)")
    worst_12_months: float | None = pydantic.Field(
        description="Worst return over any 252 trading days; null under a year of history"
    )
    worst_year: float | None = pydantic.Field(
        description="Worst return of a complete calendar year; null without one"
    )
    longest_drawdown_days: int = pydantic.Field(
        description="Most trading days spent below a previous high"
    )
    sharpe: float | None = pydantic.Field(description="Annual return / volatility, cash at 0%")
    sortino: float | None = pydantic.Field(
        description="Annual return / downside deviation (only falling days count)"
    )
    calmar: float | None = pydantic.Field(description="Annual return / |max drawdown|")
    rebalances: int
    turnover: float = pydantic.Field(
        description="One-way: what was sold (= what was bought) per year / portfolio value"
    )
    costs: float = pydantic.Field(description="Trading costs paid, as a fraction of the start")


class Relative(pydantic.BaseModel):
    """The strategy against the benchmark, on the days both have prices."""

    model_config = models.READ_CONFIG

    benchmark: str
    benchmark_annual_return: float
    excess_annual_return: float = pydantic.Field(description="Strategy - benchmark, per year")
    beta: float | None = pydantic.Field(description="Sensitivity of daily returns to the benchmark")
    correlation: float | None
    tracking_error: float = pydantic.Field(description="Annualized volatility of the difference")
    up_capture: float | None = pydantic.Field(
        description="Average return on the benchmark's up days / the benchmark's"
    )
    down_capture: float | None = pydantic.Field(
        description="Average return on the benchmark's down days / the benchmark's"
    )


class Band(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    low: float = pydantic.Field(description="5th percentile")
    median: float
    high: float = pydantic.Field(description="95th percentile")


class DrawdownOdds(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    threshold: float = pydantic.Field(description="A fall of at least this much (0.3 = 30%)")
    probability: float


class Uncertainty(pydantic.BaseModel):
    """Block bootstrap of the strategy's own daily returns: how different the same rules
    could have looked by luck of the draw."""

    model_config = models.READ_CONFIG

    paths: int
    block_days: int
    horizon_years: int
    annual_return: Band
    sharpe: Band
    max_drawdown: Band
    drawdown_odds: list[DrawdownOdds] = pydantic.Field(
        description=f"Chance of each fall within {HORIZON_YEARS} years"
    )
    note: str | None = None


class Confidence(pydantic.BaseModel):
    """How likely the Sharpe ratio is to be real rather than luck, before and after
    counting the variants tried (Bailey and Lopez de Prado 2014)."""

    model_config = models.READ_CONFIG

    trials: int = pydantic.Field(description="Distinct strategy variants backtested so far")
    probabilistic_sharpe: float = pydantic.Field(
        description="Probability that the true Sharpe ratio is above 0, for this one test"
    )
    deflated_sharpe: float = pydantic.Field(
        description="The same probability after counting every variant tried"
    )
    luck_sharpe: float = pydantic.Field(
        description="Annual Sharpe the best of this many variants with no edge would show"
    )


class PeriodReturn(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    year: int
    month: int
    value: float


def returns_of(equity: Floats) -> Floats:
    return equity[1:] / equity[:-1] - 1


def drawdown_curve(equity: Floats) -> Floats:
    return equity / np.maximum.accumulate(equity) - 1


def annualize(total: float, days: int) -> float:
    years = max(days / TRADING_DAYS, 1 / TRADING_DAYS)
    return (1 + total) ** (1 / years) - 1 if total > -1 else -1.0


def longest_under_water(equity: Floats) -> int:
    under = drawdown_curve(equity) < -1e-12
    longest = current = 0
    for flag in under:
        current = current + 1 if flag else 0
        longest = max(longest, current)
    return longest


def worst_rolling(equity: Floats, window: int) -> float | None:
    if len(equity) <= window:
        return None
    return float((equity[window:] / equity[:-window] - 1).min())


def worst_year(equity: Floats, dates: Sequence[pendulum.Date]) -> float | None:
    """Worst calendar year among those the curve covers from the previous year's last day
    to a day in the last two weeks of December."""
    ends: dict[int, int] = {}
    for index, day in enumerate(dates):
        ends[day.year] = index
    found: list[float] = []
    for year, end in ends.items():
        start = ends.get(year - 1)
        last = dates[end]
        if start is None or last.month != 12 or last.day < 17:
            continue
        found.append(float(equity[end] / equity[start] - 1))
    return min(found) if found else None


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if abs(denominator) > MIN_VOLATILITY else None


def metrics_of(
    equity: Floats,
    dates: Sequence[pendulum.Date],
    rebalances: int,
    traded: float,
    costs: float,
) -> BacktestMetrics:
    daily = returns_of(equity)
    years = max(len(daily) / TRADING_DAYS, 1 / TRADING_DAYS)
    total = float(equity[-1] / equity[0] - 1)
    annual = annualize(total, len(daily))
    volatility = float(daily.std(ddof=1) * math.sqrt(TRADING_DAYS)) if len(daily) > 1 else 0.0
    downside = (
        float(math.sqrt(np.mean(np.minimum(daily, 0) ** 2)) * math.sqrt(TRADING_DAYS))
        if len(daily)
        else 0.0
    )
    max_drawdown = float(drawdown_curve(equity).min())
    return BacktestMetrics(
        total_return=total,
        annual_return=annual,
        volatility=volatility,
        max_drawdown=max_drawdown,
        worst_12_months=worst_rolling(equity, TRADING_DAYS),
        worst_year=worst_year(equity, dates),
        longest_drawdown_days=longest_under_water(equity),
        sharpe=ratio(annual, volatility),
        sortino=ratio(annual, downside),
        calmar=ratio(annual, -max_drawdown),
        rebalances=rebalances,
        turnover=traded / years,
        costs=costs,
    )


def relative_to(
    equity: Floats,
    dates: Sequence[pendulum.Date],
    benchmark_equity: Floats,
    benchmark_dates: Sequence[pendulum.Date],
    benchmark: str,
) -> Relative | None:
    """Compare on the days both curves have; None with under 20 shared days."""
    position = {day: index for index, day in enumerate(benchmark_dates)}
    pairs = [(index, position[day]) for index, day in enumerate(dates) if day in position]
    if len(pairs) < 20:
        return None
    mine = np.array([equity[index] for index, _ in pairs])
    theirs = np.array([benchmark_equity[index] for _, index in pairs])
    ours, bench = returns_of(mine), returns_of(theirs)
    days = len(ours)
    own_annual = annualize(float(mine[-1] / mine[0] - 1), days)
    bench_annual = annualize(float(theirs[-1] / theirs[0] - 1), days)
    variance = float(bench.var(ddof=1))
    spread = float(ours.std(ddof=1)) * float(bench.std(ddof=1))
    covariance = float(np.cov(ours, bench, ddof=1)[0, 1])
    up, down = bench > 0, bench < 0
    return Relative(
        benchmark=benchmark,
        benchmark_annual_return=bench_annual,
        excess_annual_return=own_annual - bench_annual,
        beta=ratio(covariance, variance),
        correlation=ratio(covariance, spread),
        tracking_error=float((ours - bench).std(ddof=1)) * math.sqrt(TRADING_DAYS),
        up_capture=ratio(float(ours[up].mean()), float(bench[up].mean())) if up.any() else None,
        down_capture=(
            ratio(float(ours[down].mean()), float(bench[down].mean())) if down.any() else None
        ),
    )


def monthly_returns(equity: Floats, dates: Sequence[pendulum.Date]) -> list[PeriodReturn]:
    """Return of each calendar month, the first one from the start of the curve."""
    months: list[PeriodReturn] = []
    start_value = float(equity[0])
    for index, day in enumerate(dates):
        last_of_month = index == len(dates) - 1 or dates[index + 1].month != day.month
        if not last_of_month or index == 0:
            continue
        months.append(
            PeriodReturn(
                year=day.year, month=day.month, value=float(equity[index]) / start_value - 1
            )
        )
        start_value = float(equity[index])
    return months


def bootstrap_indexes(
    count: int, length: int, paths: int, block: int, generator: np.random.Generator
) -> npt.NDArray[np.int64]:
    """Stationary bootstrap (Politis and Romano 1994): blocks of random length (mean
    ``block``) starting at random days, wrapping around the end of the sample."""
    starts_here = generator.random((paths, length)) < 1 / block
    starts_here[:, 0] = True
    steps = np.arange(length)
    block_start = np.maximum.accumulate(np.where(starts_here, steps, 0), axis=1)
    origins = generator.integers(0, count, size=(paths, length))
    origin = np.take_along_axis(origins, block_start, axis=1)
    return (origin + steps - block_start) % count


def band_of(values: Floats) -> Band:
    low, median, high = np.percentile(values, [LOW, 50, HIGH])
    return Band(low=float(low), median=float(median), high=float(high))


def path_drawdowns(paths: Floats) -> Floats:
    """Max drawdown of each simulated path of daily returns (rows = paths)."""
    growth = np.cumprod(1 + paths, axis=1)
    growth = np.concatenate([np.ones((len(paths), 1)), growth], axis=1)
    return (growth / np.maximum.accumulate(growth, axis=1) - 1).min(axis=1)


def simulate(daily: Floats, length: int, paths: int = BOOTSTRAP_PATHS, seed: int = 0) -> Floats:
    generator = np.random.default_rng(seed)
    indexes = bootstrap_indexes(len(daily), length, paths, BLOCK_DAYS, generator)
    return daily[indexes]


def uncertainty_of(daily: Floats, seed: int = 0) -> Uncertainty | None:
    """Ranges for the history's length, and drawdown odds over ``HORIZON_YEARS``; None with
    under ``MIN_BOOTSTRAP_DAYS`` days."""
    count = len(daily)
    if count < MIN_BOOTSTRAP_DAYS:
        return None
    horizon = HORIZON_YEARS * TRADING_DAYS
    paths = simulate(daily, max(count, horizon), seed=seed)
    same = paths[:, :count]
    totals = np.prod(1 + same, axis=1) - 1
    annual = np.array([annualize(float(total), count) for total in totals])
    deviations = same.std(axis=1, ddof=1) * math.sqrt(TRADING_DAYS)
    sharpes = np.where(deviations > MIN_VOLATILITY, annual / np.maximum(deviations, 1e-12), 0.0)
    long_drawdowns = path_drawdowns(paths[:, :horizon])
    note = (
        f"Only {count} trading days of history: the ranges only reshuffle those days, so "
        "they understate the real uncertainty."
        if count < SHORT_HISTORY_DAYS
        else None
    )
    return Uncertainty(
        paths=len(paths),
        block_days=BLOCK_DAYS,
        horizon_years=HORIZON_YEARS,
        annual_return=band_of(annual),
        sharpe=band_of(sharpes),
        max_drawdown=band_of(path_drawdowns(same)),
        drawdown_odds=[
            DrawdownOdds(
                threshold=threshold,
                probability=float((long_drawdowns <= -threshold).mean()),
            )
            for threshold in DRAWDOWN_THRESHOLDS
        ],
        note=note,
    )


def drawdown_limit(daily: Floats, days: int, seed: int = 0) -> float | None:
    """The fall that only 5% of simulated ``days``-long paths exceed (a positive fraction)."""
    if len(daily) < MIN_BOOTSTRAP_DAYS or days < 1:
        return None
    drawdowns = path_drawdowns(simulate(daily, days, seed=seed))
    return float(-np.percentile(drawdowns, LOW))


def expected_max_sharpe(trials: int, variance: float) -> float:
    """The Sharpe ratio (per day) that the best of ``trials`` variants with no edge is
    expected to reach (Bailey and Lopez de Prado 2014, False Strategy theorem)."""
    if trials <= 1:
        return 0.0
    first = NORMAL.inv_cdf(1 - 1 / trials)
    second = NORMAL.inv_cdf(1 - 1 / (trials * math.e))
    return math.sqrt(variance) * ((1 - EULER_GAMMA) * first + EULER_GAMMA * second)


def sharpe_probability(daily: Floats, benchmark_sharpe: float) -> float | None:
    """Probabilistic Sharpe ratio: chance that the true daily Sharpe exceeds
    ``benchmark_sharpe``, allowing for skew and fat tails."""
    count = len(daily)
    deviation = float(daily.std(ddof=1)) if count > 1 else 0.0
    if count < 30 or deviation < MIN_VOLATILITY:
        return None
    sharpe = float(daily.mean()) / deviation
    centered = (daily - daily.mean()) / deviation
    skew = float(np.mean(centered**3))
    kurtosis = float(np.mean(centered**4))
    spread = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if spread <= 0:
        return None
    return NORMAL.cdf((sharpe - benchmark_sharpe) * math.sqrt(count - 1) / math.sqrt(spread))


def confidence_of(daily: Floats, trials: int) -> Confidence | None:
    """The variants tried are assumed to have no edge, so their Sharpe ratios scatter
    around 0 with the sampling variance 1 / (days - 1)."""
    count = len(daily)
    probabilistic = sharpe_probability(daily, 0.0)
    if probabilistic is None:
        return None
    luck = expected_max_sharpe(trials, 1 / (count - 1))
    deflated = sharpe_probability(daily, luck)
    return Confidence(
        trials=trials,
        probabilistic_sharpe=probabilistic,
        deflated_sharpe=deflated if deflated is not None else probabilistic,
        luck_sharpe=luck * math.sqrt(TRADING_DAYS),
    )
