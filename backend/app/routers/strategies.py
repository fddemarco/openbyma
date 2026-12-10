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
    """Replays with the user's holdings resolved once, the policy's benchmark and the
    number of variants tried so far."""

    def __init__(
        self, session: sqlmodel.Session, store: warehouse.Warehouse, today: pendulum.Date
    ) -> None:
        self.session = session
        self.today = today
        self.mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
        self.book = holdings.load_book(session)
        thresholds = summary.TemplateStore(session).load().criteria.portfolio
        self.review = holdings.PortfolioReviewer(store, self.mapping, today).review(
            self.book, thresholds
        )
        self.replayer = strategies.Replayer(
            strategies.Backtester(store, today),
            strategies.StrategyStore(session).all(),
            self.targets_of,
            benchmark=self.book.policy.benchmark,
            trials=strategies.TrialStore(session).count(),
        )

    def targets_of(self, strategy: strategies.InvestmentStrategy) -> strategies.Targets:
        return strategies.resolve(strategy, self.review, self.mapping)

    def run(
        self, strategy: strategies.InvestmentStrategy, years: int, detail: bool = False
    ) -> strategies.StrategyBacktest:
        return self.replayer.run(strategy, years, detail)

    def benchmark(self, years: int) -> strategies.StrategyBacktest:
        found = self.replayer.benchmark_result(years)
        if found is None:
            raise fastapi.HTTPException(500, "No benchmark in the investment policy")
        return found

    def starting_weights(self, strategy: strategies.InvestmentStrategy) -> dict[str, float]:
        return self.targets_of(strategy).weights

    def incubation(self, strategy: strategies.InvestmentStrategy) -> strategies.Incubation:
        incubations = strategies.IncubationStore(self.session)
        incubations.track_builtin(self.today, self.starting_weights)
        started = incubations.started().get(strategy.key)
        return strategies.Incubator(self.replayer, incubations.weights()).evaluate(
            strategy, started
        )


def save(
    session: sqlmodel.Session,
    store: warehouse.Warehouse,
    strategy: strategies.InvestmentStrategy,
    today: pendulum.Date,
) -> StrategyDetail:
    saved = strategies.StrategyStore(session).save(strategy)
    strategies.TrialStore(session).record(saved)
    weights = (
        Runner(session, store, today).targets_of(saved).weights
        if saved.universe is strategies.Universe.holdings
        else None
    )
    strategies.IncubationStore(session).sync(saved, today, weights)
    return detail(saved)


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
    """Backtest a strategy without saving it (the editor's preview); counts as a variant
    tried."""
    strategies.TrialStore(session).record(strategy)
    return Runner(session, store, today).run(strategy, years, detail=True)


@router.post("/sweep", responses={422: {"description": "The strategy doesn't use the rule"}})
def sweep(
    request: strategies.SweepRequest,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.SweepResult:
    """Replay the strategy with one rule set to each value of a grid; every value counts
    as a variant tried."""
    strategy = request.strategy
    if request.parameter not in strategies.parameters(strategy):
        raise fastapi.HTTPException(422, f"The strategy doesn't use {request.parameter}")
    runner = Runner(session, store, today)
    found = strategies.replay_grid(runner.replayer, strategy, request.parameter, years)
    variants = strategies.grid_variants(strategy, request.parameter)
    strategies.TrialStore(session).record(*(variant for _, variant in variants))
    return found


@router.post("/sweep-grid", responses={422: {"description": "A rule the strategy doesn't use"}})
def sweep_grid(
    request: strategies.GridRequest,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.GridResult:
    """Replay the strategy over a 5 x 5 grid of two rules around their chosen values; every
    cell counts as a variant tried."""
    strategy = request.strategy
    used = strategies.parameters(strategy)
    for parameter in (request.rows, request.columns):
        if parameter not in used:
            raise fastapi.HTTPException(422, f"The strategy doesn't use {parameter}")
    if request.rows == request.columns:
        raise fastapi.HTTPException(422, "Pick two different rules")
    runner = Runner(session, store, today)
    found = strategies.replay_grid_2d(
        runner.replayer, strategy, request.rows, request.columns, years
    )
    variants = strategies.grid_2d_variants(strategy, request.rows, request.columns)
    strategies.TrialStore(session).record(*(variant for _, _, variant in variants))
    return found


@router.post("/sweep-start")
def sweep_start(
    request: strategies.StartRequest,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.StartResult:
    """Replay the same rules from the first of January of each of the last ``years`` years
    up to today. No rule changes, so nothing counts as a variant tried."""
    runner = Runner(session, store, today)
    return strategies.replay_start_years(runner.replayer, request.strategy, years)


@router.post("", status_code=201, responses={409: {"description": "The key is taken"}})
def create_strategy(
    strategy: strategies.InvestmentStrategy,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> StrategyDetail:
    """Save a new strategy; its live incubation track starts today."""
    if strategies.StrategyStore(session).get(strategy.key) is not None:
        raise fastapi.HTTPException(409, f"A strategy called {strategy.key!r} exists")
    return save(session, store, strategy, today)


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
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> StrategyDetail:
    """Replace a custom strategy; changing any rule restarts its incubation today."""
    if key in strategies.BUILTIN_KEYS:
        raise fastapi.HTTPException(409, "Predefined strategies can't change: duplicate it")
    if strategies.StrategyStore(session).row(key) is None:
        raise fastapi.HTTPException(404, f"No strategy {key!r}")
    if strategy.key != key:
        raise fastapi.HTTPException(422, "The key can't change")
    return save(session, store, strategy, today)


@router.delete("/{key}", status_code=204)
def delete_strategy(key: str, session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> None:
    if key in strategies.BUILTIN_KEYS:
        raise fastapi.HTTPException(409, "Predefined strategies can't be deleted")
    if not strategies.StrategyStore(session).delete(key):
        raise fastapi.HTTPException(404, f"No strategy {key!r}")
    strategies.IncubationStore(session).delete(key)


@router.get("/{key}/backtest")
def backtest(
    key: str,
    years: int = Years,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.StrategyBacktest:
    """Replay with the detail page's extras: bootstrap ranges, drawdown curve, months."""
    return Runner(session, store, today).run(find(session, key), years, detail=True)


@router.get("/{key}/incubation")
def incubation(
    key: str,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> strategies.Incubation:
    """The live track since the strategy's rules were saved, against its failure rule."""
    return Runner(session, store, today).incubation(find(session, key))
