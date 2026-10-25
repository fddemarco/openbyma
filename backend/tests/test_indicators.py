import datetime
import math

import numpy as np
import polars as pl
import pytest
import talib

from app import indicators


def make_bars(
    close: list[float] | np.ndarray,
    spread: float = 0.01,
    volume: list[float] | np.ndarray | None = None,
    benchmark: list[float] | np.ndarray | None = None,
    symbol: str = "GGAL",
    currency: str | None = "ARS",
) -> pl.DataFrame:
    closes = np.asarray(close, dtype=np.float64)
    count = len(closes)
    opens = np.r_[closes[0], closes[:-1]]
    volumes = np.full(count, 1000.0) if volume is None else np.asarray(volume, dtype=np.float64)
    returns = [None, *(closes[1:] / closes[:-1] - 1).tolist()]
    return pl.DataFrame(
        {
            "symbol": symbol,
            "settlement": "24HS",
            "currency": currency,
            "panel": "leading-equity",
            "trade_date": [
                datetime.date(2025, 1, 1) + datetime.timedelta(days=day) for day in range(count)
            ],
            "open": opens,
            "high": np.maximum(opens, closes) * (1 + spread),
            "low": np.minimum(opens, closes) * (1 - spread),
            "close": closes,
            "volume": volumes,
            "turnover": closes * volumes,
            "daily_return": pl.Series(returns, dtype=pl.Float64),
            "benchmark_level": pl.Series(
                [None] * count if benchmark is None else np.asarray(benchmark, dtype=np.float64),
                dtype=pl.Float64,
            ),
        }
    )


def random_walk(count: int = 300, seed: int = 0, drift: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(drift, 0.02, count)))


def test_output_matches_the_row_model_and_the_catalog() -> None:
    result = indicators.compute(make_bars(random_walk()))

    assert result.columns == list(indicators.IndicatorBar.model_fields)
    catalog_columns = [entry.column for entry in indicators.CATALOG]
    assert len(catalog_columns) == len(set(catalog_columns))
    assert set(catalog_columns) <= set(indicators.COLUMNS)
    indicators.IndicatorBar.model_validate(result.row(-1, named=True))


def test_every_indicator_column_is_in_the_catalog() -> None:
    bar_columns = {"symbol", "settlement", "currency", "panel", "trade_date", "daily_return"}
    bar_columns |= {"open", "high", "low", "close", "volume", "turnover"}
    assert set(indicators.COLUMNS) - bar_columns == {entry.column for entry in indicators.CATALOG}


def test_short_tickers_are_skipped_and_empty_input_keeps_the_schema() -> None:
    short = make_bars(random_walk(indicators.MIN_BARS - 1), symbol="TINY")
    assert indicators.compute(short).is_empty()
    assert indicators.compute(short).columns == list(indicators.COLUMNS)

    both = pl.concat([short, make_bars(random_walk(60))])
    assert set(indicators.compute(both)["symbol"]) == {"GGAL"}


def test_no_nan_or_infinity_reaches_the_table() -> None:
    flat = make_bars([100.0] * 80, spread=0.0, volume=[0.0] * 80)
    result = indicators.compute(flat)
    floats = [name for name, dtype in result.schema.items() if dtype == pl.Float64]
    for name in floats:
        assert not result[name].is_nan().any(), name
        assert not result[name].is_infinite().any(), name


def test_talib_columns_are_wired_with_their_parameters() -> None:
    closes = random_walk()
    bars = make_bars(closes)
    result = indicators.compute(bars)

    assert result["sma_50"].to_list()[-1] == pytest.approx(closes[-50:].mean())
    expected_rsi = talib.RSI(closes, timeperiod=14)
    assert result["rsi_14"].to_list()[-1] == pytest.approx(expected_rsi[-1])
    # Warm-up NaN becomes null.
    assert result["rsi_14"].null_count() == 14
    assert result["sma_200"].null_count() == 199
    assert result["bb_mid"].to_list() == result["sma_20"].to_list()


def test_wilder_rsi_reference() -> None:
    # Wilder's worked example (New Concepts in Technical Trading Systems, 1978), as
    # reproduced by StockCharts: the first RSI after 14 changes is 70.53 there, computed
    # from rounded averages; unrounded it is 70.46.
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08]
    closes += [45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64]
    result = indicators.compute(make_bars(closes))
    assert result["rsi_14"][14] == pytest.approx(70.53, abs=0.1)


def test_steady_uptrend() -> None:
    closes = 100 * np.exp(np.linspace(0, 0.8, 120))
    result = indicators.compute(make_bars(closes, spread=0.002))
    last = result.row(-1, named=True)

    assert last["rsi_14"] == pytest.approx(100)
    assert last["adx_14"] > 25
    assert last["trend_regime"] == indicators.TrendRegime.uptrend
    assert last["supertrend_dir"] == 1
    assert last["psar"] < last["close"]
    assert last["linreg_slope_20"] == pytest.approx(0.8 / 119 * 252, rel=1e-6)
    assert last["linreg_r2_20"] == pytest.approx(1)
    assert last["drawdown"] == 0
    assert last["efficiency_ratio_10"] == pytest.approx(1)


def test_psar_and_supertrend_flip_on_a_reversal() -> None:
    closes = np.r_[np.linspace(100, 150, 60), np.linspace(150, 90, 60)]
    result = indicators.compute(make_bars(closes, spread=0.003))
    last = result.row(-1, named=True)
    assert last["psar"] > last["close"]
    assert last["supertrend_dir"] == -1
    assert last["trend_regime"] == indicators.TrendRegime.downtrend


def test_constant_prices_have_no_volatility_and_no_zscore() -> None:
    result = indicators.compute(make_bars([50.0] * 80, spread=0.0))
    last = result.row(-1, named=True)
    assert last["vol_cc_20"] == 0
    assert last["vol_parkinson_20"] == 0
    assert last["atr_14"] == 0
    assert last["zscore_20"] is None
    assert last["adf_pvalue_120"] is None


def test_volatility_estimators_agree_on_a_random_walk() -> None:
    result = indicators.compute(make_bars(random_walk(400, seed=3)))
    last = result.row(-1, named=True)
    # 2 % daily moves annualize to about 32 %.
    assert last["vol_cc_60"] == pytest.approx(0.02 * math.sqrt(252), rel=0.3)
    assert last["vol_ewma"] == pytest.approx(0.02 * math.sqrt(252), rel=0.4)
    assert last["garch_vol"] == pytest.approx(0.02 * math.sqrt(252), rel=0.4)
    assert last["garch_vol_forecast"] is not None
    assert result["garch_vol_forecast"].null_count() == result.height - 1


def test_obv_adds_volume_on_up_days_and_subtracts_on_down_days() -> None:
    closes = [10.0, 11.0, 10.5, 10.5, 12.0] * 5
    volumes = [100.0, 200.0, 50.0, 80.0, 300.0] * 5
    result = indicators.compute(make_bars(closes, volume=volumes))
    obv = result["obv"].to_list()
    assert obv[1] - obv[0] == 200
    assert obv[2] - obv[1] == -50
    assert obv[3] == obv[2]
    assert obv[4] - obv[3] == 300


def test_relative_volume_compares_with_the_previous_bars() -> None:
    volumes = [1000.0] * 30 + [3000.0]
    result = indicators.compute(make_bars(random_walk(31), volume=volumes))
    assert result["rel_volume_20"][-1] == pytest.approx(3)


def test_beta_and_correlation_against_itself_are_one() -> None:
    closes = random_walk(120, seed=5)
    result = indicators.compute(make_bars(closes, benchmark=closes))
    last = result.row(-1, named=True)
    assert last["beta_60"] == pytest.approx(1)
    assert last["corr_60"] == pytest.approx(1)
    assert last["rel_strength_60"] == pytest.approx(0)


def test_relative_columns_are_empty_without_a_benchmark() -> None:
    result = indicators.compute(make_bars(random_walk(120), currency="USD"))
    assert result["beta_60"].null_count() == result.height
    assert result["sharpe_60"].null_count() < result.height


def test_risk_measures_are_ordered_losses() -> None:
    result = indicators.compute(make_bars(random_walk(200, seed=7)))
    last = result.row(-1, named=True)
    assert 0 < last["var_95_60"] <= last["cvar_95_60"] <= last["evar_95_60"]
    assert last["max_drawdown_252"] >= 0
    assert result["var_95_60"].null_count() == 60


def test_hurst_and_variance_ratio_of_a_random_walk() -> None:
    result = indicators.compute(make_bars(random_walk(1500, seed=11)))
    assert result["hurst_100"].drop_nulls().mean() == pytest.approx(0.5, abs=0.1)
    assert result["variance_ratio_5_60"].drop_nulls().mean() == pytest.approx(1, abs=0.15)


def test_adf_tells_mean_reversion_from_a_random_walk() -> None:
    rng = np.random.default_rng(2)
    level = [0.0]
    for _ in range(299):
        level.append(0.5 * level[-1] + rng.normal(0, 0.02))
    reverting = indicators.compute(make_bars(100 * np.exp(np.asarray(level))))
    walking = indicators.compute(make_bars(random_walk(300, seed=2)))
    assert reverting["adf_pvalue_120"][-1] < 0.05
    assert walking["adf_pvalue_120"][-1] > 0.05
    assert reverting["half_life_60"][-1] == pytest.approx(math.log(2) / -math.log(0.5), rel=0.6)
    # Refit every 5 bars and carried forward: no gaps after the first window.
    assert reverting["adf_pvalue_120"][119:].null_count() == 0


def test_engulfing_pattern_is_reported() -> None:
    closes = np.linspace(120, 100, 30)
    bars = make_bars(closes, spread=0.001)
    count = bars.height
    # A small down candle, then a big up candle engulfing it.
    engulfed = bars.with_columns(
        pl.when(pl.int_range(count) == count - 2)
        .then(101.0)
        .when(pl.int_range(count) == count - 1)
        .then(99.0)
        .otherwise(pl.col("open"))
        .alias("open"),
        pl.when(pl.int_range(count) == count - 1)
        .then(103.0)
        .otherwise(pl.col("close"))
        .alias("close"),
    ).with_columns(
        pl.max_horizontal("open", "close").alias("high"),
        pl.min_horizontal("open", "close").alias("low"),
    )
    last = indicators.compute(engulfed).row(-1, named=True)
    assert "Engulfing Pattern" in (last["cdl_bullish"] or "")
    assert last["cdl_score"] >= 1


def test_catalog_entries_explain_themselves() -> None:
    for entry in indicators.CATALOG:
        assert entry.definition.endswith((".", "'", ")")), entry.column
        assert entry.interpretation, entry.column
