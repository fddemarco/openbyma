"""Row schema of ``analytics.indicators`` and the catalog entry describing each column."""

import datetime
import enum
from typing import Any

import pydantic

from app import models as app_models


class Family(enum.StrEnum):
    trend = "trend"
    momentum = "momentum"
    volatility = "volatility"
    volume = "volume"
    mean_reversion = "mean_reversion"
    regime = "regime"
    relative = "relative"
    risk = "risk"
    econometrics = "econometrics"
    patterns = "patterns"
    signals = "signals"


class Pane(enum.StrEnum):
    """Where the ticker chart draws a column."""

    price = "price"  # overlay on the candles
    separate = "separate"  # its own pane below the candles
    none = "none"  # readings panel only


class TrendRegime(enum.StrEnum):
    uptrend = "uptrend"
    downtrend = "downtrend"
    range = "range"


class VolatilityRegime(enum.StrEnum):
    low = "low"
    normal = "normal"
    high = "high"


class Horizon(enum.StrEnum):
    """The time scale a vote speaks about, from the longest lookback it reads."""

    short = "short"  # up to 14 bars: the next days
    medium = "medium"  # 15 to 60 bars: the next weeks
    long = "long"  # more than 60 bars: the regime


SHORT_BARS, MEDIUM_BARS = 14, 60


def horizon_of(bars: int) -> Horizon:
    if bars <= SHORT_BARS:
        return Horizon.short
    return Horizon.medium if bars <= MEDIUM_BARS else Horizon.long


class Kind(enum.StrEnum):
    """How an indicator is read."""

    overlay = "overlay"  # a level in price units, drawn on the candles
    bounded_oscillator = "bounded_oscillator"  # fixed scale with overbought/oversold zones
    oscillator = "oscillator"  # swings around zero, no fixed bounds
    statistic = "statistic"  # a measured quantity (volatility, beta, a ratio)
    test = "test"  # a p-value of a statistical test
    label = "label"  # a category or a list of names


class IndicatorInfo(pydantic.BaseModel):
    """What a column of ``analytics.indicators`` means and how to chart it."""

    model_config = app_models.READ_CONFIG

    column: str
    label: str
    family: Family
    kind: Kind
    pane: Pane
    params: str = ""
    definition: str  # what it measures, in plain words
    interpretation: str  # how to read it
    # Columns charted together in one pane (MACD line, signal and histogram).
    group: str | None = None
    reference_lines: list[float] = []
    percent: bool = False  # a fraction, shown as a percentage


class IndicatorBar(pydantic.BaseModel):
    """One ticker on one traded day with every indicator (a row of ``analytics.indicators``).

    Fractions are plain (0.012 = 1.2 %). Annualized figures use 252 trading days.
    """

    model_config = pydantic.ConfigDict(json_schema_serialization_defaults_required=True)

    symbol: str
    settlement: str
    currency: str | None = None
    panel: str | None = None
    trade_date: datetime.date
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover: float
    daily_return: float | None = None

    sma_20: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    ema_12: float | None = None
    ema_26: float | None = None
    ema_50: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    adx_14: float | None = None
    plus_di_14: float | None = None
    minus_di_14: float | None = None
    aroon_up_25: float | None = None
    aroon_down_25: float | None = None
    aroon_osc_25: float | None = None
    psar: float | None = None
    supertrend: float | None = None
    supertrend_dir: float | None = None
    tenkan: float | None = None
    kijun: float | None = None
    senkou_a: float | None = None
    senkou_b: float | None = None
    kama_10: float | None = None
    linreg_slope_20: float | None = None
    linreg_r2_20: float | None = None
    dist_sma_200: float | None = None

    rsi_14: float | None = None
    rsi_2: float | None = None
    stoch_k: float | None = None
    stoch_d: float | None = None
    stoch_rsi_14: float | None = None
    williams_r_14: float | None = None
    cci_20: float | None = None
    roc_10: float | None = None
    ppo: float | None = None
    trix_15: float | None = None
    tsi: float | None = None
    ultimate_osc: float | None = None
    momentum_12_1: float | None = None

    log_return: float | None = None
    vol_cc_20: float | None = None
    vol_cc_60: float | None = None
    vol_parkinson_20: float | None = None
    vol_garman_klass_20: float | None = None
    vol_rogers_satchell_20: float | None = None
    vol_yang_zhang_20: float | None = None
    vol_ewma: float | None = None
    atr_14: float | None = None
    atr_pct_14: float | None = None
    bb_mid: float | None = None
    bb_upper: float | None = None
    bb_lower: float | None = None
    bb_pct_b: float | None = None
    bb_bandwidth: float | None = None
    keltner_mid: float | None = None
    keltner_upper: float | None = None
    keltner_lower: float | None = None
    donchian_upper_20: float | None = None
    donchian_lower_20: float | None = None
    donchian_mid_20: float | None = None

    obv: float | None = None
    ad_line: float | None = None
    cmf_20: float | None = None
    mfi_14: float | None = None
    rel_volume_20: float | None = None
    volume_z_20: float | None = None
    avg_turnover_20: float | None = None
    vwap_20: float | None = None
    force_index_13: float | None = None
    eom_14: float | None = None
    amihud_20: float | None = None

    zscore_20: float | None = None
    dist_vwap_20: float | None = None
    autocorr_1_60: float | None = None
    variance_ratio_5_60: float | None = None
    half_life_60: float | None = None
    hurst_100: float | None = None

    efficiency_ratio_10: float | None = None
    choppiness_14: float | None = None
    vol_regime_pctile: float | None = None
    trend_regime: TrendRegime | None = None
    vol_regime: VolatilityRegime | None = None

    benchmark_return: float | None = None
    beta_60: float | None = None
    corr_60: float | None = None
    rel_strength_60: float | None = None
    sharpe_60: float | None = None
    sortino_60: float | None = None
    skew_60: float | None = None
    kurtosis_60: float | None = None
    drawdown: float | None = None

    max_drawdown_252: float | None = None
    var_95_60: float | None = None
    cvar_95_60: float | None = None
    cdar_95_60: float | None = None
    evar_95_60: float | None = None
    ulcer_index_60: float | None = None
    semi_deviation_60: float | None = None

    garch_vol: float | None = None
    garch_vol_forecast: float | None = None
    adf_pvalue_120: float | None = None
    kpss_pvalue_120: float | None = None
    vr_pvalue_5_120: float | None = None

    cdl_bullish: str | None = None
    cdl_bearish: str | None = None
    cdl_score: float | None = None

    signals_positive: int | None = None
    signals_neutral: int | None = None
    signals_negative: int | None = None


TEXT_COLUMNS = frozenset(
    {"symbol", "settlement", "currency", "panel", "trend_regime", "vol_regime"}
    | {"cdl_bullish", "cdl_bearish"}
)


class SignalGroup(pydantic.BaseModel):
    """One voting indicator, the group of look-alikes it belongs to, and its role there.

    A row of ``analytics.signal_groups``.
    """

    model_config = app_models.READ_CONFIG

    indicator: str  # the rule's key
    label: str
    family: Family
    # The ``analytics.indicators`` columns the vote reads (comma-separated in the table).
    columns: list[str]
    reading: str  # trend: high is bullish; contrarian: high is overbought
    horizon: Horizon
    bars: int  # the longest lookback the vote reads
    rule: str  # when the vote is positive, neutral or negative, in words
    group: int
    representative: bool  # its vote is the one counted for the group
    correlation: float | None  # mean |correlation| with the other members; null when alone
    coverage: float  # share of bars where it votes

    @pydantic.field_validator("columns", mode="before")
    @classmethod
    def split_columns(cls, value: object) -> object:
        return value.split(",") if isinstance(value, str) else value

    def row(self) -> dict[str, Any]:
        """The flat ``analytics.signal_groups`` row (dlt would turn a list into a child table)."""
        return self.model_dump(mode="json") | {"columns": ",".join(self.columns)}


class SignalVote(SignalGroup):
    """A ``SignalGroup`` with the indicator's vote on one bar: 1, 0, -1, or null (no data)."""

    vote: int | None
    values: dict[str, float | str | None]  # the input columns' readings on that bar
