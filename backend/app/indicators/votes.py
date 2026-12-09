"""Turns indicator readings into votes: +1 positive (bullish), 0 neutral, -1 negative (bearish).

Each rule reads one or two columns of ``analytics.indicators`` the way its catalog entry
says to read it. A vote is null while its inputs are null (warm-up), so missing data is
never counted as neutral.
"""

import enum
from collections.abc import Sequence

import polars as pl
import pydantic

from app import models as app_models
from app.indicators import models


class Reading(enum.StrEnum):
    """How a rule turns an extreme into a vote."""

    # A high value is bullish: the trend or the momentum is up.
    trend = "trend"
    # A high value is bearish: overbought prices tend to pull back, oversold ones to bounce.
    contrarian = "contrarian"


class LevelRule(pydantic.BaseModel):
    """Positive when ``column`` is more than ``band`` above ``level``, negative when below."""

    model_config = app_models.READ_CONFIG

    key: str
    label: str
    family: models.Family
    bars: int  # the longest lookback the vote depends on
    column: str
    level: str
    level_label: str
    band: float = 0.0

    def inputs(self) -> list[str]:
        return [self.column, self.level]

    def horizon(self) -> models.Horizon:
        return models.horizon_of(self.bars)

    def reading(self) -> Reading:
        return Reading.trend

    def expression(self) -> pl.Expr:
        value, level = pl.col(self.column), pl.col(self.level)
        gap = pl.when(level != 0).then(value / level - 1)
        return vote(gap, -self.band, self.band, Reading.trend)

    def describe(self) -> str:
        subject = "The close" if self.column == "close" else self.column_label()
        if self.band == 0:
            return f"Positive when {subject.lower()} is above {self.level_label}, negative below."
        return (
            f"Positive when {subject.lower()} is more than {self.band:.0%} above "
            f"{self.level_label}, negative when more than {self.band:.0%} below, else neutral."
        )

    def column_label(self) -> str:
        return self.label.split(" vs ")[0]


class ZoneRule(pydantic.BaseModel):
    """A vote from where ``column`` sits relative to a ``lower`` and an ``upper`` threshold."""

    model_config = app_models.READ_CONFIG

    key: str
    label: str
    family: models.Family
    bars: int  # the longest lookback the vote depends on
    column: str
    lower: float
    upper: float
    rule_reading: Reading = Reading.trend

    def inputs(self) -> list[str]:
        return [self.column]

    def horizon(self) -> models.Horizon:
        return models.horizon_of(self.bars)

    def reading(self) -> Reading:
        return self.rule_reading

    def expression(self) -> pl.Expr:
        return vote(pl.col(self.column), self.lower, self.upper, self.rule_reading)

    def describe(self) -> str:
        above, below = ("positive", "negative")
        if self.rule_reading == Reading.contrarian:
            above, below = ("negative (overbought)", "positive (oversold)")
        if self.lower == self.upper:
            return f"{above.capitalize()} above {self.upper:g}, {below} below."
        return (
            f"{above.capitalize()} above {self.upper:g}, {below} below {self.lower:g}, "
            "neutral in between."
        )


class RegimeRule(pydantic.BaseModel):
    """Positive in an uptrend regime, negative in a downtrend, neutral in a range."""

    model_config = app_models.READ_CONFIG

    key: str
    label: str
    family: models.Family
    bars: int  # the longest lookback the vote depends on
    column: str

    def inputs(self) -> list[str]:
        return [self.column]

    def horizon(self) -> models.Horizon:
        return models.horizon_of(self.bars)

    def reading(self) -> Reading:
        return Reading.trend

    def expression(self) -> pl.Expr:
        regime = pl.col(self.column)
        return (
            pl.when(regime == models.TrendRegime.uptrend.value)
            .then(1)
            .when(regime == models.TrendRegime.downtrend.value)
            .then(-1)
            .when(regime.is_not_null())
            .then(0)
            .cast(pl.Int8)
        )

    def describe(self) -> str:
        return "Positive in an uptrend, negative in a downtrend, neutral in a range."


type Rule = LevelRule | ZoneRule | RegimeRule


def vote(value: pl.Expr, lower: float, upper: float, reading: Reading) -> pl.Expr:
    sign = 1 if reading == Reading.trend else -1
    return (
        pl.when(value > upper)
        .then(sign)
        .when(value < lower)
        .then(-sign)
        .when(value.is_not_null())
        .then(0)
        .cast(pl.Int8)
    )


TREND, MOMENTUM = models.Family.trend, models.Family.momentum
VOLATILITY, VOLUME = models.Family.volatility, models.Family.volume
MEAN_REVERSION, REGIME = models.Family.mean_reversion, models.Family.regime
RELATIVE, PATTERNS = models.Family.relative, models.Family.patterns
CONTRARIAN = Reading.contrarian
# Closes within 1 % of an average are too close to call.
AVERAGE_BAND = 0.01


def above_average(column: str, label: str, bars: int) -> LevelRule:
    return LevelRule(
        key=f"close_vs_{column}",
        bars=bars,
        label=f"Close vs {label}",
        family=TREND,
        column="close",
        level=column,
        level_label=label,
        band=AVERAGE_BAND,
    )


# Every directional indicator. Columns that measure size rather than direction (volatility,
# volume levels, risk, p-values) have no vote.
RULES: list[Rule] = [
    above_average("sma_20", "SMA 20", bars=20),
    above_average("sma_50", "SMA 50", bars=50),
    above_average("sma_200", "SMA 200", bars=200),
    above_average("ema_12", "EMA 12", bars=12),
    above_average("ema_26", "EMA 26", bars=26),
    above_average("ema_50", "EMA 50", bars=50),
    above_average("kama_10", "KAMA", bars=10),
    LevelRule(
        key="close_vs_psar",
        bars=10,
        label="Close vs Parabolic SAR",
        family=TREND,
        column="close",
        level="psar",
        level_label="the Parabolic SAR",
    ),
    ZoneRule(
        key="supertrend_dir",
        bars=10,
        label="SuperTrend direction",
        family=TREND,
        column="supertrend_dir",
        lower=0,
        upper=0,
    ),
    ZoneRule(key="macd", bars=26, label="MACD", family=TREND, column="macd", lower=0, upper=0),
    ZoneRule(
        key="macd_hist",
        bars=26,
        label="MACD vs signal",
        family=TREND,
        column="macd_hist",
        lower=0,
        upper=0,
    ),
    LevelRule(
        key="plus_di_vs_minus_di",
        bars=14,
        label="+DI vs -DI",
        family=TREND,
        column="plus_di_14",
        level="minus_di_14",
        level_label="-DI",
    ),
    ZoneRule(
        key="aroon_osc_25",
        bars=25,
        label="Aroon oscillator",
        family=TREND,
        column="aroon_osc_25",
        lower=-50,
        upper=50,
    ),
    LevelRule(
        key="tenkan_vs_kijun",
        bars=26,
        label="Ichimoku tenkan vs kijun",
        family=TREND,
        column="tenkan",
        level="kijun",
        level_label="the kijun",
    ),
    ZoneRule(
        key="linreg_slope_20",
        bars=20,
        label="Regression slope",
        family=TREND,
        column="linreg_slope_20",
        lower=-0.1,
        upper=0.1,
    ),
    ZoneRule(
        key="rsi_14",
        bars=14,
        label="RSI 14",
        family=MOMENTUM,
        column="rsi_14",
        lower=30,
        upper=70,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="rsi_2",
        bars=2,
        label="RSI 2",
        family=MOMENTUM,
        column="rsi_2",
        lower=10,
        upper=90,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="stoch_k",
        bars=14,
        label="Stochastic %K",
        family=MOMENTUM,
        column="stoch_k",
        lower=20,
        upper=80,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="stoch_rsi_14",
        bars=14,
        label="Stochastic RSI",
        family=MOMENTUM,
        column="stoch_rsi_14",
        lower=20,
        upper=80,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="williams_r_14",
        bars=14,
        label="Williams %R",
        family=MOMENTUM,
        column="williams_r_14",
        lower=-80,
        upper=-20,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="ultimate_osc",
        bars=28,
        label="Ultimate oscillator",
        family=MOMENTUM,
        column="ultimate_osc",
        lower=30,
        upper=70,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="cci_20", bars=20, label="CCI", family=MOMENTUM, column="cci_20", lower=-100, upper=100
    ),
    ZoneRule(
        key="roc_10", bars=10, label="ROC 10", family=MOMENTUM, column="roc_10", lower=-1, upper=1
    ),
    ZoneRule(key="ppo", bars=26, label="PPO", family=MOMENTUM, column="ppo", lower=0, upper=0),
    ZoneRule(
        key="trix_15", bars=15, label="TRIX", family=MOMENTUM, column="trix_15", lower=0, upper=0
    ),
    ZoneRule(key="tsi", bars=25, label="TSI", family=MOMENTUM, column="tsi", lower=0, upper=0),
    ZoneRule(
        key="momentum_12_1",
        bars=252,
        label="Momentum 12-1",
        family=MOMENTUM,
        column="momentum_12_1",
        lower=0,
        upper=0,
    ),
    ZoneRule(
        key="bb_pct_b",
        bars=20,
        label="Bollinger %B",
        family=VOLATILITY,
        column="bb_pct_b",
        lower=0,
        upper=1,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="mfi_14",
        bars=14,
        label="MFI",
        family=VOLUME,
        column="mfi_14",
        lower=20,
        upper=80,
        rule_reading=CONTRARIAN,
    ),
    ZoneRule(
        key="cmf_20",
        bars=20,
        label="Chaikin money flow",
        family=VOLUME,
        column="cmf_20",
        lower=-0.05,
        upper=0.05,
    ),
    ZoneRule(
        key="force_index_13",
        bars=13,
        label="Force index",
        family=VOLUME,
        column="force_index_13",
        lower=0,
        upper=0,
    ),
    ZoneRule(
        key="eom_14",
        bars=14,
        label="Ease of movement",
        family=VOLUME,
        column="eom_14",
        lower=0,
        upper=0,
    ),
    ZoneRule(
        key="zscore_20",
        bars=20,
        label="Z-score 20",
        family=MEAN_REVERSION,
        column="zscore_20",
        lower=-2,
        upper=2,
        rule_reading=CONTRARIAN,
    ),
    RegimeRule(
        key="trend_regime", bars=50, label="Trend regime", family=REGIME, column="trend_regime"
    ),
    ZoneRule(
        key="rel_strength_60",
        bars=60,
        label="Relative strength",
        family=RELATIVE,
        column="rel_strength_60",
        lower=0,
        upper=0,
    ),
    ZoneRule(
        key="cdl_score",
        bars=1,
        label="Candlestick patterns",
        family=PATTERNS,
        column="cdl_score",
        lower=0,
        upper=0,
    ),
]


def vote_table(bars: pl.DataFrame, rules: Sequence[Rule] | None = None) -> pl.DataFrame:
    """One Int8 column per rule, named by its key: +1, 0, -1 or null."""
    return bars.select(rule.expression().alias(rule.key) for rule in rules or RULES)
