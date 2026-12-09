"""Groups indicators whose votes move together and keeps one representative per group.

Many indicators restate each other: the close above its 12-bar EMA, above its 10-bar KAMA
and above the Parabolic SAR are mostly the same fact. Counting all of them would let one
idea outvote the rest. So the votes of every rule (``votes.RULES``) are correlated over
every ticker and day and grouped by average-linkage clustering on the absolute
correlation, and each group sends one voter: the member that best stands for the others.

Only votes of the same grain can share a group. A grain is a horizon (each vote goes to the
configured horizon nearest its lookback), a family (trend, momentum, volume...) and a
reading (trend, or overbought/oversold, which bets against the trend). A 20-bar and a
200-bar trend answer different questions even when they correlate in a trending sample,
and an overbought reading must not be absorbed by the trend it bets against.

Correlation clustering is used rather than PCA because a principal component is a blend
of every indicator: it has no reading of its own, and turning it into a positive or
negative vote would need an arbitrary threshold. A representative is a real indicator
with a catalog entry, so every counted vote can be traced to a chart.
"""

import math
from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import polars as pl
import pydantic

from app import models as app_models
from app.indicators import models, votes

# Fewer paired votes than this is no evidence of redundancy: the pair stays apart.
MIN_OVERLAP = 250
# Short, medium and long term: the 20-, 50- and 200-day averages traders watch (about a
# month, a quarter and a year), Dow's minor, intermediate and primary trends.
DEFAULT_HORIZONS = (20, 50, 200)
FAMILIES = list(models.Family)
READINGS = list(votes.Reading)
COUNT_COLUMNS = ("signals_positive", "signals_neutral", "signals_negative")


class SignalSettings(pydantic.BaseModel):
    """How votes are cast, grouped and counted (``indicators`` pipeline params)."""

    model_config = app_models.READ_CONFIG

    horizons: list[int] = pydantic.Field(default=list(DEFAULT_HORIZONS), min_length=1)
    # The method behind signals_positive / _neutral / _negative; both are stored per horizon.
    method: votes.SignalMethod = votes.SignalMethod.standard
    significance: float = pydantic.Field(default=votes.SIGNIFICANCE, gt=0)
    # Votes whose average absolute correlation reaches this form a group.
    correlation: float = pydantic.Field(default=0.6, gt=0, le=1)

    @pydantic.field_validator("horizons")
    @classmethod
    def sorted_positive(cls, value: list[int]) -> list[int]:
        if any(horizon < 1 for horizon in value):
            raise ValueError("horizons are bar counts of at least 1")
        return sorted(set(value))


def horizon_of(bars: int, horizons: Sequence[int]) -> int:
    """The horizon nearest to ``bars`` on a log scale (10 is as far from 20 as 40 is)."""
    return min(horizons, key=lambda horizon: (abs(math.log(bars / horizon)), horizon))


def correlations(table: pl.DataFrame) -> npt.NDArray[np.float64]:
    """Absolute pairwise correlation of the vote columns, over the rows where both vote.

    A pair with too few common rows or a constant vote correlates 0.
    """
    values = table.cast(pl.Float64).fill_null(np.nan).to_numpy()
    count = values.shape[1]
    matrix = np.eye(count)
    present = ~np.isnan(values)
    for first in range(count):
        for second in range(first + 1, count):
            common = present[:, first] & present[:, second]
            if common.sum() < MIN_OVERLAP:
                continue
            left, right = values[common, first], values[common, second]
            if left.std() == 0 or right.std() == 0:
                continue
            value = abs(float(np.corrcoef(left, right)[0, 1]))
            matrix[first, second] = matrix[second, first] = value
    return matrix


def cluster(matrix: npt.NDArray[np.float64], threshold: float) -> list[list[int]]:
    """Average-linkage clusters: merge the two closest groups while they correlate enough."""
    groups = [[index] for index in range(len(matrix))]
    while len(groups) > 1:
        best, pair = -1.0, (0, 0)
        for first in range(len(groups)):
            for second in range(first + 1, len(groups)):
                linkage = float(matrix[np.ix_(groups[first], groups[second])].mean())
                if linkage > best:
                    best, pair = linkage, (first, second)
        if best < threshold:
            break
        first, second = pair
        groups[first] = sorted(groups[first] + groups[second])
        del groups[second]
    return sorted(groups)


def select(
    bars: pl.DataFrame,
    settings: SignalSettings | None = None,
    rules: Sequence[votes.Rule] | None = None,
) -> list[models.SignalGroup]:
    """Every rule with its grain, its group and whether it is the group's representative.

    The representative maximizes its mean correlation with the other members times its
    coverage (the share of bars where it votes), so a long-warm-up indicator such as
    SMA 200 does not leave most bars without a vote.
    """
    config = settings or SignalSettings()
    chosen = votes.RULES if rules is None else rules
    table = votes.vote_table(bars, config.method, config.significance, chosen)
    matrix = correlations(table)
    present = ~np.isnan(table.cast(pl.Float64).fill_null(np.nan).to_numpy())
    coverage = present.mean(axis=0) if table.height else np.zeros(len(chosen))
    grains: dict[tuple[int, int, int], list[int]] = {}
    for index, rule in enumerate(chosen):
        grain = (
            horizon_of(rule.bars, config.horizons),
            FAMILIES.index(rule.family),
            READINGS.index(rule.reading),
        )
        grains.setdefault(grain, []).append(index)
    clusters = [
        [indexes[member] for member in members]
        for _, indexes in sorted(grains.items())
        for members in cluster(matrix[np.ix_(indexes, indexes)], config.correlation)
    ]
    groups: list[models.SignalGroup] = []
    for number, members in enumerate(clusters, start=1):
        mean_correlation = {
            index: float(np.mean([matrix[index, other] for other in members if other != index]))
            if len(members) > 1
            else None
            for index in members
        }
        leader = max(
            members,
            key=lambda index: ((mean_correlation[index] or 1.0) * coverage[index], -index),
        )
        for index in members:
            rule = chosen[index]
            groups.append(
                models.SignalGroup(
                    indicator=rule.key,
                    label=rule.label,
                    family=rule.family,
                    columns=list(rule.columns),
                    reading=rule.reading.value,
                    method=config.method.value,
                    significance=config.significance,
                    horizon=horizon_of(rule.bars, config.horizons),
                    bars=rule.bars,
                    rule=rule.describe(config.method, config.significance),
                    group=number,
                    representative=index == leader,
                    correlation=mean_correlation[index],
                    coverage=float(coverage[index]),
                )
            )
    return groups


def counted_votes(
    bars: pl.DataFrame,
    groups: list[models.SignalGroup],
    settings: SignalSettings,
    rules: Sequence[votes.Rule] | None = None,
) -> dict[int, list[pl.Expr]]:
    """The representatives' vote expressions, by horizon."""
    horizons = {group.indicator: group.horizon for group in groups if group.representative}
    chosen = votes.RULES if rules is None else rules
    by_horizon: dict[int, list[pl.Expr]] = {}
    for rule in chosen:
        if rule.key in horizons:
            expression = rule.expression(settings.method, settings.significance)
            by_horizon.setdefault(horizons[rule.key], []).append(expression)
    return by_horizon


def tally(expressions: list[pl.Expr], value: int) -> pl.Expr:
    if not expressions:
        return pl.lit(0, dtype=pl.Int64)
    return pl.sum_horizontal(
        (expression == value).fill_null(False).cast(pl.Int64) for expression in expressions
    )


def count(
    bars: pl.DataFrame,
    groups: list[models.SignalGroup],
    settings: SignalSettings | None = None,
    rules: Sequence[votes.Rule] | None = None,
) -> pl.DataFrame:
    """``bars`` with the number of representatives voting positive, neutral and negative.

    A representative without a vote on a bar (warm-up) is in none of the three counts.
    """
    config = settings or SignalSettings()
    expressions = [
        expression
        for horizon in counted_votes(bars, groups, config, rules).values()
        for expression in horizon
    ]
    return bars.with_columns(
        tally(expressions, 1).alias("signals_positive"),
        tally(expressions, 0).alias("signals_neutral"),
        tally(expressions, -1).alias("signals_negative"),
    )


def horizon_counts(
    bars: pl.DataFrame,
    groups: list[models.SignalGroup],
    settings: SignalSettings | None = None,
    rules: Sequence[votes.Rule] | None = None,
) -> pl.DataFrame:
    """One row per bar and horizon: the counted votes of that horizon (``signal_counts``)."""
    config = settings or SignalSettings()
    frames = [
        bars.select(
            "symbol",
            "settlement",
            "trade_date",
            pl.lit(config.method.value).alias("method"),
            pl.lit(horizon, dtype=pl.Int64).alias("horizon"),
            tally(expressions, 1).alias("positive"),
            tally(expressions, 0).alias("neutral"),
            tally(expressions, -1).alias("negative"),
        )
        for horizon, expressions in sorted(counted_votes(bars, groups, config, rules).items())
    ]
    return pl.concat(frames) if frames else pl.DataFrame()
