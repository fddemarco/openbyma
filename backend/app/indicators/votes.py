"""Turns indicator readings into votes: +1 positive (bullish), 0 neutral, -1 negative (bearish).

Two methods define when a reading is neutral:

- ``standard``: TradingView's Technical Ratings rules for the indicators it rates (moving
  averages: price above or below; RSI below 30 and rising; Stochastic below 20 with %K above
  %D; MACD above or below its signal...), and the zones in each catalog entry for the rest.
- ``statistical``: a reading is neutral unless it is too large to be noise. Distances and
  returns become z-scores against a random walk with the ticker's own volatility,
  sign-based oscillators are scaled by their own typical size (rolling root mean square),
  and the vote stays neutral while ``|z|`` is below the significance level (1.96 for 95 %).
  Bounded oscillators and on/off states keep their standard rule.

A vote is null while its inputs are null (warm-up), so missing data is never neutral.
Rules that compare with the previous bar need the rows sorted by date within each ticker.
"""

import dataclasses
import enum
import math
from collections.abc import Callable, Sequence

import polars as pl

from app.indicators import arrays, models

KEYS = ("symbol", "settlement")
# Neutral unless |z| reaches this: the two-sided 95 % level.
SIGNIFICANCE = 1.96
# Bars of history used to measure an oscillator's typical size.
SCALE_BARS = 120


class Reading(enum.StrEnum):
    """How a rule turns an extreme into a vote."""

    # A high value is bullish: the trend or the momentum is up.
    trend = "trend"
    # A high value is bearish: overbought prices tend to pull back, oversold ones to bounce.
    contrarian = "contrarian"


class SignalMethod(enum.StrEnum):
    standard = "standard"
    statistical = "statistical"


@dataclasses.dataclass(frozen=True)
class Rule:
    """One directional indicator's vote under both methods."""

    key: str
    label: str
    family: models.Family
    bars: int  # the longest lookback the vote reads
    reading: Reading
    columns: tuple[str, ...]  # the ``analytics.indicators`` columns it reads
    standard_text: str
    standard: Callable[[], pl.Expr]
    statistical_text: str | None = None
    statistical: Callable[[float], pl.Expr] | None = None

    def expression(self, method: SignalMethod, significance: float = SIGNIFICANCE) -> pl.Expr:
        if method == SignalMethod.statistical and self.statistical is not None:
            return self.statistical(significance)
        return self.standard()

    def describe(self, method: SignalMethod, significance: float = SIGNIFICANCE) -> str:
        if method == SignalMethod.statistical and self.statistical_text is not None:
            return self.statistical_text.format(z=significance)
        return self.standard_text


def column(name: str) -> pl.Expr:
    return pl.col(name)


def previous(expression: pl.Expr) -> pl.Expr:
    return expression.shift(1).over(KEYS)


def ternary(positive: pl.Expr, negative: pl.Expr, inputs: Sequence[pl.Expr]) -> pl.Expr:
    """+1 where ``positive``, -1 where ``negative``, 0 otherwise; null if an input is null."""
    missing = pl.any_horizontal(value.is_null() for value in inputs)
    return (
        pl.when(missing)
        .then(None)
        .when(positive)
        .then(1)
        .when(negative)
        .then(-1)
        .otherwise(0)
        .cast(pl.Int8)
    )


def sign(value: pl.Expr) -> pl.Expr:
    return ternary(value > 0, value < 0, [value])


def significant(score: pl.Expr, significance: float) -> pl.Expr:
    return ternary(score >= significance, score <= -significance, [score])


def standardized(value: pl.Expr, bars: float) -> pl.Expr:
    """A log distance or return in units of a random walk's spread over ``bars`` bars."""
    daily = column("vol_cc_20") / math.sqrt(arrays.TRADING_DAYS)
    spread = daily * math.sqrt(bars)
    return pl.when(spread > 0).then(value / spread)


def scaled(value: pl.Expr) -> pl.Expr:
    """``value`` over its rolling root mean square: how far from zero, in its usual size."""
    size = (value**2).rolling_mean(SCALE_BARS, min_samples=SCALE_BARS // 2).sqrt().over(KEYS)
    return pl.when(size > 0).then(value / size)


def significant_text(quantity: str, scale: str = "") -> str:
    return (
        f"Positive or negative only when {quantity} is at least {{z:g}} standard deviations "
        f"from zero{scale}; neutral otherwise."
    )


TREND, MOMENTUM = models.Family.trend, models.Family.momentum
VOLUME, MEAN_REVERSION = models.Family.volume, models.Family.mean_reversion
RELATIVE, PATTERNS = models.Family.relative, models.Family.patterns
TRENDING, CONTRARIAN = Reading.trend, Reading.contrarian


def above_average(name: str, label: str, bars: int) -> Rule:
    close, average = column("close"), column(name)
    return Rule(
        key=f"close_vs_{name}",
        label=f"Close vs {label}",
        family=TREND,
        bars=bars,
        reading=TRENDING,
        columns=("close", name, "vol_cc_20"),
        standard_text=f"Positive when the close is above {label}, negative below (TradingView).",
        standard=lambda: ternary(close > average, close < average, [close, average]),
        # Under a random walk the close sits about sigma * sqrt(n / 3) from its n-bar mean.
        statistical_text=significant_text(
            f"the log distance of the close from {label}",
            ", in units of a random walk's spread around an average of that length",
        ),
        statistical=lambda z: significant(standardized((close / average).log(), bars / 3), z),
    )


def sign_rule(key: str, label: str, family: models.Family, bars: int, text: str) -> Rule:
    """Positive above zero, negative below; statistical: scaled by its own typical size."""
    value = column(key)
    return Rule(
        key=key,
        label=label,
        family=family,
        bars=bars,
        reading=TRENDING,
        columns=(key,),
        standard_text=text,
        standard=lambda: sign(value),
        statistical_text=significant_text(
            label, f", measured in its typical size over the last {SCALE_BARS} bars"
        ),
        statistical=lambda z: significant(scaled(value), z),
    )


def zone_rule(
    key: str,
    label: str,
    family: models.Family,
    bars: int,
    zone: tuple[float, float],
    reading: Reading,
    text: str,
) -> Rule:
    """A vote from where the column sits relative to the catalog's two thresholds."""
    value = column(key)
    lower, upper = zone
    high, low = value > upper, value < lower
    positive, negative = (high, low) if reading == TRENDING else (low, high)
    return Rule(
        key=key,
        label=label,
        family=family,
        bars=bars,
        reading=reading,
        columns=(key,),
        standard_text=text,
        standard=lambda: ternary(positive, negative, [value]),
    )


def turning_rule(key: str, label: str, bars: int, zone: tuple[float, float]) -> Rule:
    """TradingView's oscillator rule: oversold and rising is positive, overbought and
    falling is negative."""
    value = column(key)
    lower, upper = zone
    rising, falling = value > previous(value), value < previous(value)
    return Rule(
        key=key,
        label=label,
        family=MOMENTUM,
        bars=bars,
        reading=CONTRARIAN,
        columns=(key,),
        standard_text=(
            f"Positive when below {lower:g} and rising, negative when above {upper:g} and "
            "falling, neutral otherwise (TradingView)."
        ),
        standard=lambda: ternary(
            (value < lower) & rising, (value > upper) & falling, [value, previous(value)]
        ),
    )


def stochastic() -> pl.Expr:
    fast, slow = column("stoch_k"), column("stoch_d")
    return ternary(
        (fast < 20) & (slow < 20) & (fast > slow),
        (fast > 80) & (slow > 80) & (fast < slow),
        [fast, slow],
    )


def stochastic_rsi() -> pl.Expr:
    value, average, close = column("stoch_rsi_14"), column("ema_50"), column("close")
    rising, falling = value > previous(value), value < previous(value)
    return ternary(
        (close < average) & (value < 20) & rising,
        (close > average) & (value > 80) & falling,
        [value, previous(value), average],
    )


def directional() -> pl.Expr:
    plus, minus, strength = column("plus_di_14"), column("minus_di_14"), column("adx_14")
    rising, falling = strength > previous(strength), strength < previous(strength)
    return ternary(
        (plus > minus) & (strength > 20) & rising,
        (plus < minus) & (strength > 20) & falling,
        [plus, minus, strength, previous(strength)],
    )


def ichimoku() -> pl.Expr:
    span_a, span_b = column("senkou_a"), column("senkou_b")
    tenkan, kijun, close = column("tenkan"), column("kijun"), column("close")
    return ternary(
        (span_a > span_b) & (kijun > span_a) & (tenkan > kijun) & (close > tenkan),
        (span_a < span_b) & (kijun < span_a) & (tenkan < kijun) & (close < tenkan),
        [span_a, span_b, tenkan, kijun],
    )


def regime() -> pl.Expr:
    label = column("trend_regime")
    return ternary(
        label == models.TrendRegime.uptrend.value,
        label == models.TrendRegime.downtrend.value,
        [label],
    )


def momentum_10() -> pl.Expr:
    value = column("roc_10")
    return ternary(value > previous(value), value < previous(value), [value, previous(value)])


def regression_score() -> pl.Expr:
    """The t-statistic of the 20-bar regression slope, from its R squared (18 degrees of
    freedom)."""
    slope, fit = column("linreg_slope_20"), column("linreg_r2_20")
    return pl.when(fit < 1).then((fit * 18 / (1 - fit)).sqrt() * slope.sign())


def log_return(name: str, percent: bool) -> pl.Expr:
    value = column(name) / 100 if percent else column(name)
    return (1 + value).log()


def plain_sign(key: str, label: str, family: models.Family, bars: int, text: str) -> Rule:
    return Rule(
        key=key,
        label=label,
        family=family,
        bars=bars,
        reading=TRENDING,
        columns=(key,),
        standard_text=text,
        standard=lambda: sign(column(key)),
    )


def return_rule(
    key: str, label: str, family: models.Family, bars: int, text: str, quantity: str
) -> Rule:
    """Positive above zero; statistical: in units of the ticker's volatility over ``bars``."""
    return Rule(
        key=key,
        label=label,
        family=family,
        bars=bars,
        reading=TRENDING,
        columns=(key, "vol_cc_20"),
        standard_text=text,
        standard=lambda: sign(column(key)),
        statistical_text=significant_text(
            quantity, f", in units of the ticker's volatility over {bars} bars"
        ),
        statistical=lambda z: significant(standardized(log_return(key, False), bars), z),
    )


RULES: list[Rule] = [
    above_average("sma_20", "SMA 20", 20),
    above_average("sma_50", "SMA 50", 50),
    above_average("sma_200", "SMA 200", 200),
    above_average("ema_12", "EMA 12", 12),
    above_average("ema_26", "EMA 26", 26),
    above_average("ema_50", "EMA 50", 50),
    above_average("kama_10", "KAMA", 10),
    Rule(
        key="ichimoku",
        label="Ichimoku cloud",
        family=TREND,
        bars=52,
        reading=TRENDING,
        columns=("senkou_a", "senkou_b", "kijun", "tenkan", "close"),
        standard_text=(
            "Positive when span A is above span B, the kijun above span A, the tenkan above "
            "the kijun and the close above the tenkan; negative for the mirror image "
            "(TradingView)."
        ),
        standard=ichimoku,
    ),
    Rule(
        key="close_vs_psar",
        label="Close vs Parabolic SAR",
        family=TREND,
        bars=10,
        reading=TRENDING,
        columns=("close", "psar"),
        standard_text="Positive when the close is above the SAR dots, negative below.",
        standard=lambda: ternary(
            column("close") > column("psar"),
            column("close") < column("psar"),
            [column("close"), column("psar")],
        ),
    ),
    plain_sign(
        "supertrend_dir",
        "SuperTrend direction",
        TREND,
        10,
        "Positive in a SuperTrend uptrend, negative in a downtrend.",
    ),
    sign_rule(
        "macd_hist",
        "MACD vs signal",
        TREND,
        35,
        "Positive when MACD is above its signal line, negative below (TradingView).",
    ),
    sign_rule("macd", "MACD", TREND, 26, "Positive when MACD is above zero, negative below."),
    Rule(
        key="adx_14",
        label="ADX / DI",
        family=TREND,
        bars=14,
        reading=TRENDING,
        columns=("plus_di_14", "minus_di_14", "adx_14"),
        standard_text=(
            "Positive when +DI is above -DI with ADX above 20 and rising; negative when +DI "
            "is below -DI with ADX above 20 and falling (TradingView)."
        ),
        standard=directional,
    ),
    zone_rule(
        "aroon_osc_25",
        "Aroon oscillator",
        TREND,
        25,
        (-50, 50),
        TRENDING,
        "Positive above 50, negative below -50, neutral in between.",
    ),
    Rule(
        key="linreg_slope_20",
        label="Regression slope",
        family=TREND,
        bars=20,
        reading=TRENDING,
        columns=("linreg_slope_20", "linreg_r2_20"),
        standard_text="Positive when the 20-bar regression line rises, negative when it falls.",
        standard=lambda: sign(column("linreg_slope_20")),
        statistical_text=significant_text("the slope's t-statistic"),
        statistical=lambda z: significant(regression_score(), z),
    ),
    Rule(
        key="trend_regime",
        label="Trend regime",
        family=TREND,
        bars=50,
        reading=TRENDING,
        columns=("trend_regime",),
        standard_text="Positive in an uptrend regime, negative in a downtrend, neutral in a range.",
        standard=regime,
    ),
    turning_rule("rsi_14", "RSI 14", 14, (30, 70)),
    zone_rule(
        "rsi_2",
        "RSI 2",
        MOMENTUM,
        2,
        (10, 90),
        CONTRARIAN,
        "Positive (oversold) below 10, negative (overbought) above 90 (Connors).",
    ),
    Rule(
        key="stoch_k",
        label="Stochastic",
        family=MOMENTUM,
        bars=14,
        reading=CONTRARIAN,
        columns=("stoch_k", "stoch_d"),
        standard_text=(
            "Positive when %K and %D are below 20 with %K above %D, negative when both are "
            "above 80 with %K below %D (TradingView)."
        ),
        standard=stochastic,
    ),
    Rule(
        key="stoch_rsi_14",
        label="Stochastic RSI",
        family=MOMENTUM,
        bars=28,
        reading=CONTRARIAN,
        columns=("stoch_rsi_14", "close", "ema_50"),
        standard_text=(
            "Positive in a downtrend (close below EMA 50) when below 20 and rising, negative "
            "in an uptrend when above 80 and falling (TradingView, on the smoothed line)."
        ),
        standard=stochastic_rsi,
    ),
    turning_rule("williams_r_14", "Williams %R", 14, (-80, -20)),
    turning_rule("cci_20", "CCI", 20, (-100, 100)),
    zone_rule(
        "ultimate_osc",
        "Ultimate oscillator",
        MOMENTUM,
        28,
        (30, 70),
        TRENDING,
        "Positive above 70, negative below 30 (TradingView).",
    ),
    Rule(
        key="roc_10",
        label="Momentum 10",
        family=MOMENTUM,
        bars=10,
        reading=TRENDING,
        columns=("roc_10", "vol_cc_20"),
        standard_text="Positive when the 10-bar momentum rises, negative when it falls "
        "(TradingView).",
        standard=momentum_10,
        statistical_text=significant_text(
            "the 10-bar log return", ", in units of the ticker's volatility over 10 bars"
        ),
        statistical=lambda z: significant(standardized(log_return("roc_10", True), 10), z),
    ),
    sign_rule("ppo", "PPO", MOMENTUM, 26, "Positive above zero, negative below."),
    sign_rule("trix_15", "TRIX", MOMENTUM, 45, "Positive above zero, negative below."),
    sign_rule("tsi", "TSI", MOMENTUM, 38, "Positive above zero, negative below."),
    return_rule(
        "momentum_12_1",
        "Momentum 12-1",
        MOMENTUM,
        231,
        "Positive when the 12-1 month return is above zero, negative below.",
        "the 12-1 month log return",
    ),
    zone_rule(
        "mfi_14",
        "MFI",
        VOLUME,
        14,
        (20, 80),
        CONTRARIAN,
        "Positive (oversold) below 20, negative (overbought) above 80.",
    ),
    zone_rule(
        "cmf_20",
        "Chaikin money flow",
        VOLUME,
        20,
        (-0.05, 0.05),
        TRENDING,
        "Positive above 0.05 (buying pressure), negative below -0.05.",
    ),
    sign_rule("force_index_13", "Force index", VOLUME, 13, "Positive above zero, negative below."),
    sign_rule("eom_14", "Ease of movement", VOLUME, 14, "Positive above zero, negative below."),
    zone_rule(
        "bb_pct_b",
        "Bollinger %B",
        MEAN_REVERSION,
        20,
        (0, 1),
        CONTRARIAN,
        "Positive (oversold) below the lower band, negative above the upper band.",
    ),
    Rule(
        key="zscore_20",
        label="Z-score 20",
        family=MEAN_REVERSION,
        bars=20,
        reading=CONTRARIAN,
        columns=("zscore_20",),
        standard_text="Positive (oversold) below -2, negative (overbought) above 2.",
        standard=lambda: ternary(
            column("zscore_20") < -2, column("zscore_20") > 2, [column("zscore_20")]
        ),
        statistical_text="Positive (oversold) below -{z:g}, negative (overbought) above {z:g}.",
        statistical=lambda z: ternary(
            column("zscore_20") <= -z, column("zscore_20") >= z, [column("zscore_20")]
        ),
    ),
    return_rule(
        "rel_strength_60",
        "Relative strength",
        RELATIVE,
        60,
        "Positive when the ticker beat the S&P Merval over 60 bars, negative when it lagged.",
        "the 60-bar excess return",
    ),
    plain_sign(
        "cdl_score",
        "Candlestick patterns",
        PATTERNS,
        1,
        "Positive when bullish patterns outnumber bearish ones on the bar.",
    ),
]


def vote_table(
    bars: pl.DataFrame,
    method: SignalMethod = SignalMethod.standard,
    significance: float = SIGNIFICANCE,
    rules: Sequence[Rule] | None = None,
) -> pl.DataFrame:
    """One Int8 column per rule, named by its key: +1, 0, -1 or null."""
    chosen = RULES if rules is None else rules
    return bars.select(rule.expression(method, significance).alias(rule.key) for rule in chosen)
