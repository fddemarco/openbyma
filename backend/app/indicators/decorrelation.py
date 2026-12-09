"""Groups indicators whose votes move together and keeps one representative per group.

Many indicators restate each other: the close above its 20-bar average, above its 12-bar
EMA and above the Parabolic SAR are mostly the same fact. Counting all of them would let
one idea outvote the rest. So the votes of every rule (``votes.RULES``) are correlated over
every ticker and day, grouped by average-linkage clustering on the absolute correlation
within each grain (the same horizon and the same reading), and each group sends one voter:
the member that best stands for the others.

Correlation clustering is used rather than PCA because a principal component is a blend
of every indicator: it has no reading of its own, and turning it into a positive or
negative vote would need an arbitrary threshold. A representative is a real indicator
with a catalog entry, so every counted vote can be traced to a chart.
"""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import polars as pl

from app.indicators import models, votes

# Indicators whose votes correlate this much (on average, in absolute value) form a group.
CLUSTER_CORRELATION = 0.6
# Fewer paired votes than this is no evidence of redundancy: the pair stays apart.
MIN_OVERLAP = 250
HORIZONS = list(models.Horizon)
READINGS = list(votes.Reading)
COUNT_COLUMNS = ("signals_positive", "signals_neutral", "signals_negative")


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
    threshold: float = CLUSTER_CORRELATION,
    rules: Sequence[votes.Rule] | None = None,
) -> list[models.SignalGroup]:
    """Every rule with its group and whether it is the group's representative.

    Only votes of the same grain (horizon and reading) can share a group: a 20-bar and a
    200-bar trend answer different questions even when they correlate in a trending sample,
    and an overbought reading must not be absorbed by the trend it bets against.
    The representative maximizes its mean correlation with the other members times its
    coverage (the share of bars where it votes), so a long-warm-up indicator such as
    SMA 200 does not leave most bars without a vote.
    """
    chosen = rules or votes.RULES
    table = votes.vote_table(bars, chosen)
    matrix = correlations(table)
    present = ~np.isnan(table.cast(pl.Float64).fill_null(np.nan).to_numpy())
    coverage = present.mean(axis=0) if table.height else np.zeros(len(chosen))
    grains: dict[tuple[int, int], list[int]] = {}
    for index, rule in enumerate(chosen):
        grain = (HORIZONS.index(rule.horizon()), READINGS.index(rule.reading()))
        grains.setdefault(grain, []).append(index)
    clusters = [
        [indexes[member] for member in members]
        for _, indexes in sorted(grains.items())
        for members in cluster(matrix[np.ix_(indexes, indexes)], threshold)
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
                    columns=rule.inputs(),
                    reading=rule.reading().value,
                    horizon=rule.horizon(),
                    bars=rule.bars,
                    rule=rule.describe(),
                    group=number,
                    representative=index == leader,
                    correlation=mean_correlation[index],
                    coverage=float(coverage[index]),
                )
            )
    return groups


def count(
    bars: pl.DataFrame,
    groups: list[models.SignalGroup],
    rules: Sequence[votes.Rule] | None = None,
) -> pl.DataFrame:
    """``bars`` with the number of representatives voting positive, neutral and negative.

    A representative without a vote on a bar (warm-up) is in none of the three counts.
    """
    keys = {group.indicator for group in groups if group.representative}
    representatives = [rule for rule in rules or votes.RULES if rule.key in keys]
    expressions = [rule.expression() for rule in representatives]

    def tally(value: int) -> pl.Expr:
        if not expressions:
            return pl.lit(0, dtype=pl.Int64)
        return pl.sum_horizontal(
            (expression == value).fill_null(False).cast(pl.Int64) for expression in expressions
        )

    return bars.with_columns(
        tally(1).alias("signals_positive"),
        tally(0).alias("signals_neutral"),
        tally(-1).alias("signals_negative"),
    )
