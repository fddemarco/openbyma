"""Named investment strategies: list, explain, define your own, and backtest to compare."""

import fastapi
import pendulum
import pydantic
import sqlmodel

from app import db, holdings, market, models, strategies, summary, warehouse

router = fastapi.APIRouter(prefix="/strategies", tags=["strategies"])

Years = fastapi.Query(5, ge=1, le=20, description="Replay the last this many years")


class StrategyDetail(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    strategy: strategies.InvestmentStrategy
    steps: list[str] = pydantic.Field(description="The rules in plain words")


class StrategyComparison(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    years: int
    benchmark: strategies.StrategyBacktest
    results: list[strategies.StrategyBacktest]


def get_today() -> pendulum.Date:
    """Today in New York (Yahoo prices); tests override it."""
    return market.NYSE.today()


def detail(strategy: strategies.InvestmentStrategy) -> StrategyDetail:
    return StrategyDetail(strategy=strategy, steps=strategies.describe(strategy))


class Runner:
    """Backtests with the user's holdings resolved once."""

    def __init__(
        self, session: sqlmodel.Session, store: warehouse.Warehouse, today: pendulum.Date
    ) -> None:
        self.session = session
        self.mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
        self.book = holdings.load_book(session)
        self.backtester = strategies.Backtester(store, today)
        thresholds = summary.TemplateStore(session).load().criteria.portfolio
        self.review = holdings.PortfolioReviewer(store, self.mapping, today).review(
            self.book, thresholds
        )

    def run(
        self, strategy: strategies.InvestmentStrategy, years: int
    ) -> strategies.StrategyBacktest:
        targets = strategies.resolve(strategy, self.review, self.mapping)
        return self.backtester.run(strategy, targets, years)

    def benchmark(self, years: int) -> strategies.StrategyBacktest:
        symbol = self.book.policy.benchmark
        strategy = strategies.InvestmentStrategy(
            key="benchmark",
            name=f"{symbol} (benchmark)",
            universe=strategies.Universe.custom,
            assets=[strategies.AssetWeight(symbol=symbol, weight=1)],
        )
        return self.run(strategy, years)


def find(session: sqlmodel.Session, key: str) -> strategies.InvestmentStrategy:
    strategy = strategies.StrategyStore(session).get(key)
    if strategy is None:
        raise fastapi.HTTPException(404, f"No strategy {key!r}")
    return strategy


@router.get("")
def list_strategies(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[StrategyDetail]:
    return [detail(strategy) for strategy in strategies.StrategyStore(session).all()]


@router.get("/compare")
def compare(
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> StrategyComparison:
    """Backtest every strategy over the same years, with the benchmark."""
    runner = Runner(session, store, today)
    return StrategyComparison(
        years=years,
        benchmark=runner.benchmark(years),
        results=[
            runner.run(strategy, years) for strategy in strategies.StrategyStore(session).all()
        ],
    )


@router.post("/preview")
def preview(
    strategy: strategies.InvestmentStrategy,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.StrategyBacktest:
    """Backtest a strategy without saving it (the editor's preview)."""
    return Runner(session, store, today).run(strategy, years)


@router.post("", status_code=201, responses={409: {"description": "The key is taken"}})
def create_strategy(
    strategy: strategies.InvestmentStrategy,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> StrategyDetail:
    if strategies.StrategyStore(session).get(strategy.key) is not None:
        raise fastapi.HTTPException(409, f"A strategy called {strategy.key!r} exists")
    return detail(strategies.StrategyStore(session).save(strategy))


@router.get("/{key}")
def get_strategy(
    key: str, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> StrategyDetail:
    return detail(find(session, key))


@router.put("/{key}", responses={409: {"description": "Predefined strategies can't change"}})
def update_strategy(
    key: str,
    strategy: strategies.InvestmentStrategy,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> StrategyDetail:
    if key in strategies.BUILTIN_KEYS:
        raise fastapi.HTTPException(409, "Predefined strategies can't change: duplicate it")
    if strategies.StrategyStore(session).row(key) is None:
        raise fastapi.HTTPException(404, f"No strategy {key!r}")
    if strategy.key != key:
        raise fastapi.HTTPException(422, "The key can't change")
    return detail(strategies.StrategyStore(session).save(strategy))


@router.delete("/{key}", status_code=204)
def delete_strategy(key: str, session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> None:
    if key in strategies.BUILTIN_KEYS:
        raise fastapi.HTTPException(409, "Predefined strategies can't be deleted")
    if not strategies.StrategyStore(session).delete(key):
        raise fastapi.HTTPException(404, f"No strategy {key!r}")


@router.get("/{key}/backtest")
def backtest(
    key: str,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.StrategyBacktest:
    return Runner(session, store, today).run(find(session, key), years)
