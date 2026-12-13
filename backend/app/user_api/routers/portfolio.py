"""Portfolio optimization over a liquidity-filtered universe, backtested walk-forward."""

import functools

import fastapi

from app import config, portfolio, warehouse

router = fastapi.APIRouter(prefix="/portfolio", tags=["portfolio"])


@functools.cache
def get_tracker() -> portfolio.ExperimentTracker:
    """FastAPI dependency; tests override it."""
    settings = config.get_settings()
    return portfolio.TrackioTracker(settings.trackio_dir(), settings.trackio_url)


@router.get("/strategies")
def strategies() -> list[portfolio.StrategyInfo]:
    return portfolio.infos()


@router.get("/risk-measures")
def risk_measures() -> list[portfolio.RiskMeasureInfo]:
    """What a risk cap can limit, with the method, presets per risk profile and references."""
    return portfolio.risk_measures()


@router.post("/universe")
def universe(
    universe_filter: portfolio.UniverseFilter,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[portfolio.UniverseTicker]:
    """Every ticker with its liquidity, marked included or excluded (with the reason)."""
    try:
        return portfolio.UniverseSelector(store).select(universe_filter)
    except portfolio.MissingDataError as error:
        raise fastapi.HTTPException(409, str(error)) from error


@router.post("/optimize")
def optimize(
    request: portfolio.PortfolioRequest,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    experiments: portfolio.ExperimentTracker = fastapi.Depends(get_tracker),
) -> portfolio.PortfolioResult:
    try:
        return portfolio.PortfolioOptimizer(store, experiments).run(request)
    except portfolio.MissingDataError as error:
        raise fastapi.HTTPException(409, str(error)) from error


@router.get("/experiments")
def experiments() -> portfolio.ExperimentInfo:
    settings = config.get_settings()
    return portfolio.ExperimentInfo(
        project=portfolio.PROJECT,
        dashboard_url=settings.trackio_url,
        directory=str(settings.trackio_dir()),
        command="make trackio",
    )
