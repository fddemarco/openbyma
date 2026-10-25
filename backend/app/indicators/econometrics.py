"""Econometric models with arch: GARCH volatility and stationarity tests."""

import logging
import math
import warnings

import arch
import numpy as np
import polars as pl
from arch import unitroot
from arch.utility import exceptions

from app.indicators import arrays

log = logging.getLogger(__name__)

MIN_RETURNS = 120
TEST_WINDOW = 120
# Tests are refit every few bars and carried forward in between: a fit per bar costs
# seconds per ticker and the p-values barely move from one bar to the next.
TEST_STEP = 5
# arch fits better on returns in percent.
PERCENT = 100
TEST_COLUMNS = ("adf_pvalue_120", "kpss_pvalue_120", "vr_pvalue_5_120")


def econometrics(bars: pl.DataFrame) -> pl.DataFrame:
    returns = arrays.floats(bars["daily_return"])
    garch_vol, garch_forecast = garch(returns)
    tests = stationarity_tests(np.log(arrays.floats(bars["close"])))
    return bars.with_columns(
        arrays.column("garch_vol", garch_vol),
        arrays.column("garch_vol_forecast", garch_forecast),
        *(arrays.column(name, values) for name, values in tests.items()),
    ).with_columns(pl.col(name).forward_fill(limit=TEST_STEP - 1) for name in tests)


def garch(returns: arrays.FloatArray) -> tuple[arrays.FloatArray, arrays.FloatArray]:
    """Annualized GARCH(1,1) conditional volatility (Student-t errors), fit once in-sample.

    The forecast is the next bar's volatility, stored on the latest bar only.
    """
    count = len(returns)
    conditional = np.full(count, np.nan)
    forecast = np.full(count, np.nan)
    known = ~np.isnan(returns)
    if known.sum() < MIN_RETURNS:
        return conditional, forecast
    model = arch.arch_model(
        returns[known] * PERCENT, mean="Constant", vol="GARCH", p=1, q=1, dist="t"
    )
    try:
        with warnings.catch_warnings():
            # Convergence warnings are expected on short, illiquid series; checked below.
            warnings.simplefilter("ignore")
            fitted = model.fit(disp="off")
    except (ValueError, np.linalg.LinAlgError) as error:
        log.debug("GARCH fit failed: %s", error)
        return conditional, forecast
    if fitted.convergence_flag != 0:
        log.debug("GARCH fit did not converge (flag %s)", fitted.convergence_flag)
        return conditional, forecast
    scale = math.sqrt(arrays.TRADING_DAYS) / PERCENT
    conditional[known] = np.asarray(fitted.conditional_volatility, dtype=np.float64) * scale
    next_variance = np.asarray(fitted.forecast(horizon=1, reindex=False).variance)[-1, 0]
    forecast[-1] = math.sqrt(float(next_variance)) * scale
    return conditional, forecast


def stationarity_tests(log_close: arrays.FloatArray) -> dict[str, arrays.FloatArray]:
    """p-values over a rolling window of log prices.

    ADF: null = unit root (low p means mean reverting). KPSS: null = stationary
    (low p means a trend or random walk). Variance ratio: null = random walk.
    """
    count = len(log_close)
    results = {name: np.full(count, np.nan) for name in TEST_COLUMNS}
    for end in range(TEST_WINDOW - 1, count):
        if (end - TEST_WINDOW + 1) % TEST_STEP != 0 and end != count - 1:
            continue
        window = log_close[end - TEST_WINDOW + 1 : end + 1]
        if np.isnan(window).any() or np.ptp(window) == 0:
            continue
        with warnings.catch_warnings():
            # KPSS warns when its p-value is clipped to the 0.01-0.10 table range.
            warnings.simplefilter("ignore")
            try:
                results["adf_pvalue_120"][end] = unitroot.ADF(window, trend="c").pvalue
                results["kpss_pvalue_120"][end] = unitroot.KPSS(window, trend="c", lags=-1).pvalue
                results["vr_pvalue_5_120"][end] = unitroot.VarianceRatio(window, lags=5).pvalue
            except (exceptions.InfeasibleTestException, ValueError, np.linalg.LinAlgError) as error:
                log.debug("stationarity test failed: %s", error)
    return results
