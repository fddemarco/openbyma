import numpy as np
import polars as pl
import pytest

from app import indicators
from tests import test_indicators


def zone(
    key: str, reading: indicators.Reading = indicators.Reading.trend, bars: int = 14
) -> indicators.ZoneRule:
    return indicators.ZoneRule(
        key=key,
        bars=bars,
        label=key,
        family=indicators.Family.momentum,
        column=key,
        lower=30,
        upper=70,
        rule_reading=reading,
    )


def test_zone_votes_follow_the_reading_and_keep_missing_data_missing() -> None:
    bars = pl.DataFrame({"rsi": [80.0, 50.0, 20.0, None]})
    trend = indicators.vote_table(bars, [zone("rsi")])["rsi"].to_list()
    contrarian = indicators.vote_table(bars, [zone("rsi", indicators.Reading.contrarian)])
    assert trend == [1, 0, -1, None]
    assert contrarian["rsi"].to_list() == [-1, 0, 1, None]


def test_level_votes_leave_a_neutral_band_around_the_average() -> None:
    rule = indicators.LevelRule(
        key="close_vs_sma",
        bars=20,
        label="Close vs SMA",
        family=indicators.Family.trend,
        column="close",
        level="sma",
        level_label="SMA",
        band=0.01,
    )
    bars = pl.DataFrame({"close": [103.0, 100.5, 97.0, 100.0], "sma": [100.0, 100.0, 100.0, None]})
    assert indicators.vote_table(bars, [rule])["close_vs_sma"].to_list() == [1, 0, -1, None]
    assert "1%" in rule.describe()


def test_regime_votes() -> None:
    rule = indicators.RegimeRule(
        key="trend_regime",
        bars=50,
        label="Trend",
        family=indicators.Family.regime,
        column="trend_regime",
    )
    bars = pl.DataFrame({"trend_regime": ["uptrend", "range", "downtrend", None]})
    assert indicators.vote_table(bars, [rule])["trend_regime"].to_list() == [1, 0, -1, None]


def test_every_rule_reads_existing_columns_and_has_a_unique_key() -> None:
    keys = [rule.key for rule in indicators.RULES]
    assert len(keys) == len(set(keys))
    for rule in indicators.RULES:
        assert set(rule.inputs()) <= set(indicators.COLUMNS), rule.key
        assert rule.describe()


def look_alikes(count: int = 600, seed: int = 0) -> pl.DataFrame:
    """``a`` and its near copy ``b`` (opposite sign: redundancy ignores direction), and ``c``."""
    rng = np.random.default_rng(seed)
    first = rng.uniform(0, 100, count)
    flipped = 100 - first + rng.normal(0, 3, count)
    return pl.DataFrame({"a": first, "b": flipped, "c": rng.uniform(0, 100, count)})


def test_look_alikes_share_a_group_and_only_one_is_counted() -> None:
    bars = look_alikes()
    rules: list[indicators.Rule] = [zone("a"), zone("b"), zone("c")]

    groups = indicators.select(bars, rules=rules)

    by_key = {group.indicator: group for group in groups}
    assert by_key["a"].group == by_key["b"].group != by_key["c"].group
    assert by_key["a"].representative != by_key["b"].representative
    assert by_key["c"].representative
    assert by_key["c"].correlation is None
    assert by_key["a"].correlation is not None and by_key["a"].correlation > 0.6

    counted = indicators.count(bars, groups, rules)
    totals = counted.select(
        pl.sum_horizontal("signals_positive", "signals_neutral", "signals_negative")
    ).to_series()
    assert totals.to_list() == [2] * bars.height


def test_too_little_overlap_is_no_evidence_of_redundancy() -> None:
    bars = look_alikes(count=100)
    two: list[indicators.Rule] = [zone("a"), zone("b")]
    groups = indicators.select(bars, rules=two)
    assert all(group.representative for group in groups)


def test_representative_prefers_the_member_with_data() -> None:
    bars = look_alikes(count=1200).with_columns(
        pl.when(pl.int_range(pl.len()) < 600).then(None).otherwise(pl.col("a")).alias("a")
    )
    two: list[indicators.Rule] = [zone("a"), zone("b")]
    groups = indicators.select(bars, rules=two)
    by_key = {group.indicator: group for group in groups}
    assert by_key["a"].group == by_key["b"].group
    assert by_key["b"].representative
    assert by_key["a"].coverage == pytest.approx(0.5)


def test_missing_votes_are_in_no_count() -> None:
    bars = pl.DataFrame({"a": [80.0, None]})
    one: list[indicators.Rule] = [zone("a")]
    counted = indicators.count(bars, indicators.select(bars, rules=one), one)
    assert counted["signals_positive"].to_list() == [1, 0]
    assert counted["signals_neutral"].to_list() == [0, 0]


def test_compute_adds_counts_from_fewer_indicators_than_it_votes_with() -> None:
    frames = [
        test_indicators.make_bars(test_indicators.random_walk(300, seed=seed), symbol=f"T{seed}")
        for seed in range(4)
    ]
    result = indicators.compute(pl.concat(frames))

    groups = indicators.select(result)
    representatives = sum(group.representative for group in groups)
    assert {group.indicator for group in groups} == {rule.key for rule in indicators.RULES}
    assert representatives < len(indicators.RULES)
    assert result.schema["signals_positive"] == pl.Int64
    totals = result.select(
        pl.sum_horizontal("signals_positive", "signals_neutral", "signals_negative")
    ).to_series()
    assert max(totals.to_list()) <= representatives
    assert totals.to_list()[-1] > 0


def test_group_rows_are_flat_for_the_warehouse() -> None:
    one: list[indicators.Rule] = [zone("a")]
    group = indicators.select(look_alikes(), rules=one)[0]
    row = group.row()
    assert row["columns"] == "a"
    assert indicators.SignalGroup.model_validate(row).columns == ["a"]


def test_look_alikes_of_another_grain_stay_apart() -> None:
    bars = look_alikes()
    other_horizon: list[indicators.Rule] = [zone("a"), zone("b", bars=200)]
    other_reading: list[indicators.Rule] = [zone("a"), zone("b", indicators.Reading.contrarian)]
    for rules in (other_horizon, other_reading):
        groups = indicators.select(bars, rules=rules)
        assert all(group.representative for group in groups)
        assert len({group.group for group in groups}) == 2


def test_horizons_come_from_the_lookback() -> None:
    assert [indicators.horizon_of(bars) for bars in (2, 14, 15, 60, 61, 252)] == [
        "short",
        "short",
        "medium",
        "medium",
        "long",
        "long",
    ]
    horizons = {rule.key: rule.horizon() for rule in indicators.RULES}
    assert horizons["close_vs_sma_200"] == horizons["momentum_12_1"] == "long"
    assert horizons["rsi_2"] == "short"
