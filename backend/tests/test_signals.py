import math
from collections.abc import Sequence

import numpy as np
import polars as pl
import pytest

from app import indicators
from tests import test_indicators

STANDARD, STATISTICAL = indicators.SignalMethod.standard, indicators.SignalMethod.statistical


def rule(key: str) -> indicators.Rule:
    return next(candidate for candidate in indicators.RULES if candidate.key == key)


def votes_of(
    key: str, bars: pl.DataFrame, method: indicators.SignalMethod = STANDARD
) -> list[object]:
    return indicators.vote_table(bars, method, rules=[rule(key)])[key].to_list()


def ticker(**columns: Sequence[float | None]) -> pl.DataFrame:
    count = len(next(iter(columns.values())))
    return pl.DataFrame({"symbol": ["GGAL"] * count, "settlement": ["24HS"] * count, **columns})


def test_moving_averages_follow_tradingview_and_keep_missing_data_missing() -> None:
    bars = ticker(close=[101.0, 99.0, 100.0], sma_20=[100.0, 100.0, None])
    assert votes_of("close_vs_sma_20", bars) == [1, -1, None]


def test_rsi_needs_an_extreme_and_a_turn() -> None:
    bars = ticker(rsi_14=[25.0, 28.0, 26.0, 75.0, 72.0, 50.0])
    assert votes_of("rsi_14", bars) == [None, 1, 0, 0, -1, 0]


def test_stochastic_needs_both_lines_in_the_zone_and_a_cross() -> None:
    bars = ticker(stoch_k=[15.0, 10.0, 85.0, 50.0], stoch_d=[12.0, 12.0, 90.0, 40.0])
    assert votes_of("stoch_k", bars) == [1, 0, -1, 0]


def test_previous_bar_is_taken_within_each_ticker() -> None:
    bars = pl.DataFrame(
        {
            "symbol": ["AAA", "AAA", "BBB", "BBB"],
            "settlement": ["24HS"] * 4,
            "rsi_14": [20.0, 25.0, 10.0, 15.0],
        }
    )
    assert votes_of("rsi_14", bars) == [None, 1, None, 1]


def test_statistical_votes_are_neutral_within_noise() -> None:
    daily = 0.02
    annual = daily * math.sqrt(252)
    spread = daily * math.sqrt(50 / 3)
    closes = [100 * math.exp(gap * spread) for gap in (3.0, 1.0, -2.5)]
    bars = ticker(close=closes, sma_50=[100.0] * 3, vol_cc_20=[annual] * 3)
    assert votes_of("close_vs_sma_50", bars, STATISTICAL) == [1, 0, -1]
    assert votes_of("close_vs_sma_50", bars, STANDARD) == [1, 1, -1]
    described = rule("close_vs_sma_50").describe(STATISTICAL, 1.96)
    assert "1.96" in described


def test_statistical_sign_votes_scale_by_typical_size() -> None:
    values = [1.0, -1.0] * 60 + [3.0, 0.5]
    bars = ticker(macd=values)
    assert votes_of("macd", bars, STATISTICAL)[-2:] == [1, 0]
    assert votes_of("macd", bars, STANDARD)[-2:] == [1, 1]


def test_every_rule_reads_existing_columns_and_has_a_unique_key() -> None:
    keys = [candidate.key for candidate in indicators.RULES]
    assert len(keys) == len(set(keys))
    for candidate in indicators.RULES:
        assert set(candidate.columns) <= set(indicators.COLUMNS), candidate.key
        assert candidate.describe(STANDARD)
        assert candidate.describe(STATISTICAL)


def test_horizons_are_the_nearest_on_a_log_scale() -> None:
    horizons = [20, 50, 200]
    assert [indicators.horizon_of(bars, horizons) for bars in (1, 26, 35, 100, 252)] == [
        20,
        20,
        50,
        50,
        200,
    ]
    assert indicators.horizon_of(14, [10, 50, 100, 200]) == 10
    settings = indicators.SignalSettings(horizons=[200, 10, 10])
    assert settings.horizons == [10, 200]
    with pytest.raises(ValueError, match="horizons"):
        indicators.SignalSettings(horizons=[0, 20])


def zone(key: str, family: indicators.Family = indicators.Family.momentum) -> indicators.Rule:
    return indicators.Rule(
        key=key,
        label=key,
        family=family,
        bars=14,
        reading=indicators.Reading.trend,
        columns=(key,),
        standard_text="test",
        standard=lambda: (
            pl.when(pl.col(key) > 70)
            .then(1)
            .when(pl.col(key) < 30)
            .then(-1)
            .when(pl.col(key).is_not_null())
            .then(0)
            .cast(pl.Int8)
        ),
    )


def look_alikes(count: int = 600, seed: int = 0) -> pl.DataFrame:
    """``a`` and its near copy ``b`` (opposite sign: redundancy ignores direction), and ``c``."""
    rng = np.random.default_rng(seed)
    first = rng.uniform(0, 100, count)
    flipped = 100 - first + rng.normal(0, 3, count)
    return pl.DataFrame({"a": first, "b": flipped, "c": rng.uniform(0, 100, count)})


def test_look_alikes_share_a_group_and_only_one_is_counted() -> None:
    bars = look_alikes()
    rules = [zone("a"), zone("b"), zone("c")]

    groups = indicators.select(bars, rules=rules)

    by_key = {group.indicator: group for group in groups}
    assert by_key["a"].group == by_key["b"].group != by_key["c"].group
    assert by_key["a"].representative != by_key["b"].representative
    assert by_key["c"].representative
    assert by_key["c"].correlation is None
    assert by_key["a"].correlation is not None and by_key["a"].correlation > 0.6

    counted = indicators.count(bars, groups, rules=rules)
    totals = counted.select(
        pl.sum_horizontal("signals_positive", "signals_neutral", "signals_negative")
    ).to_series()
    assert totals.to_list() == [2] * bars.height


def test_look_alikes_of_another_family_stay_apart() -> None:
    rules = [zone("a"), zone("b", indicators.Family.volume)]
    groups = indicators.select(look_alikes(), rules=rules)
    assert all(group.representative for group in groups)


def test_too_little_overlap_is_no_evidence_of_redundancy() -> None:
    groups = indicators.select(look_alikes(count=100), rules=[zone("a"), zone("b")])
    assert all(group.representative for group in groups)


def test_representative_prefers_the_member_with_data() -> None:
    bars = look_alikes(count=1200).with_columns(
        pl.when(pl.int_range(pl.len()) < 600).then(None).otherwise(pl.col("a")).alias("a")
    )
    groups = indicators.select(bars, rules=[zone("a"), zone("b")])
    by_key = {group.indicator: group for group in groups}
    assert by_key["a"].group == by_key["b"].group
    assert by_key["b"].representative
    assert by_key["a"].coverage == pytest.approx(0.5)


def test_missing_votes_are_in_no_count() -> None:
    bars = pl.DataFrame({"a": [80.0, None]})
    one = [zone("a")]
    counted = indicators.count(bars, indicators.select(bars, rules=one), rules=one)
    assert counted["signals_positive"].to_list() == [1, 0]
    assert counted["signals_neutral"].to_list() == [0, 0]


def test_compute_counts_and_horizon_counts_agree() -> None:
    frames = [
        test_indicators.make_bars(test_indicators.random_walk(300, seed=seed), symbol=f"T{seed}")
        for seed in range(4)
    ]
    result = indicators.compute(pl.concat(frames))
    settings = indicators.SignalSettings()

    groups = indicators.select(result, settings)
    assert {group.indicator for group in groups} == {rule.key for rule in indicators.RULES}
    assert sum(group.representative for group in groups) < len(indicators.RULES)
    assert {group.horizon for group in groups} == set(indicators.DEFAULT_HORIZONS)
    for group in groups:
        mates = [other for other in groups if other.group == group.group]
        assert {(other.horizon, other.family, other.reading) for other in mates} == {
            (group.horizon, group.family, group.reading)
        }
    assert result.schema["signals_positive"] == pl.Int64

    per_horizon = indicators.horizon_counts(result, groups, settings)
    summed = per_horizon.group_by("symbol", "settlement", "trade_date").agg(
        pl.col("positive").sum(), pl.col("negative").sum()
    )
    joined = result.join(summed, on=["symbol", "settlement", "trade_date"])
    assert (joined["signals_positive"] == joined["positive"]).all()
    assert (joined["signals_negative"] == joined["negative"]).all()


def test_group_rows_are_flat_for_the_warehouse() -> None:
    group = indicators.select(look_alikes(), rules=[zone("a")])[0]
    row = group.row()
    assert row["columns"] == "a"
    assert indicators.SignalGroup.model_validate(row).columns == ["a"]
