"""Run the alert checks with everything they read from the app database and the
warehouse, and send the alerts that fired."""

import logging
from collections.abc import Callable, Sequence

import pendulum
import sqlmodel

from app import holdings, instruments, models, strategies, summary, warehouse
from app.alerts import channels, evaluator, store

log = logging.getLogger(__name__)

# Loads after which the alerts are checked: BYMA prices, and the signal counts.
CHECKED_AFTER = frozenset({"byma_candles", "indicators"})

RECENT_DAYS = 7


def tracker_for(
    session: sqlmodel.Session,
    data: warehouse.Warehouse,
    recent_days: int = RECENT_DAYS,
) -> instruments.InstrumentTracker:
    """My instruments with every alert rule and the alerts of the last ``recent_days``."""
    alerts = store.AlertStore(session)
    return instruments.InstrumentTracker(
        data,
        holdings.load_book(session),
        instruments.WatchlistStore(session).all(),
        list(session.exec(sqlmodel.select(models.CedearMapping)).all()),
        alerts.rules(),
        alerts.events(since=pendulum.now("UTC").subtract(days=recent_days)),
    )


class StrategyChecker:
    """The live track of a saved strategy; replays are set up on first use only."""

    def __init__(
        self, session: sqlmodel.Session, data: warehouse.Warehouse, today: pendulum.Date
    ) -> None:
        self.session = session
        self.data = data
        self.today = today
        self.incubator: strategies.Incubator | None = None
        self.started: dict[str, pendulum.Date] = {}

    def setup(self) -> strategies.Incubator:
        if self.incubator is None:
            mapping = list(self.session.exec(sqlmodel.select(models.CedearMapping)).all())
            book = holdings.load_book(self.session)
            thresholds = summary.TemplateStore(self.session).load().criteria.portfolio
            review = holdings.PortfolioReviewer(self.data, mapping, self.today).review(
                book, thresholds
            )
            replayer = strategies.Replayer(
                strategies.Backtester(self.data, self.today),
                strategies.StrategyStore(self.session).all(),
                lambda strategy: strategies.resolve(strategy, review, mapping),
                benchmark=book.policy.benchmark,
            )
            incubations = strategies.IncubationStore(self.session)
            incubations.track_builtin(
                self.today, lambda strategy: replayer.targets_of(strategy).weights
            )
            self.incubator = strategies.Incubator(replayer, incubations.weights())
            self.started = incubations.started()
        return self.incubator

    def track_builtin(self) -> None:
        """Start the predefined strategies' live tracks, if not started yet."""
        self.setup()

    def __call__(self, key: str) -> strategies.Incubation | None:
        strategy = strategies.StrategyStore(self.session).get(key)
        if strategy is None:
            return None
        incubator = self.setup()
        return incubator.evaluate(strategy, self.started.get(key))


def run_checks(
    session: sqlmodel.Session, data: warehouse.Warehouse, today: pendulum.Date
) -> list[models.AlertEventRead]:
    judge = evaluator.AlertEvaluator(
        tracker_for(session, data), StrategyChecker(session, data, today)
    )
    return store.AlertStore(session).check(judge)


def send(
    events: list[models.AlertEventRead],
    rules: list[models.AlertRuleRead],
    notifiers: Sequence[channels.Notifier],
) -> tuple[int, list[str]]:
    """Send the alerts of rules with ``email`` (send) on through every channel.

    Returns how many alerts went out and the channels that took them.
    """
    sending = {rule.id for rule in rules if rule.email}
    chosen = [event for event in events if event.rule_id in sending]
    delivered = channels.deliver(chosen, notifiers)
    return (len(chosen) if delivered else 0), delivered


class AfterLoadCheck:
    """Checks the alerts after a load of a source in ``CHECKED_AFTER`` and sends what fires.

    Given to ``etl.execute_run`` as its ``after`` callback; never fails the run.
    """

    def __init__(
        self,
        sessions: Callable[[], sqlmodel.Session],
        data: Callable[[], warehouse.Warehouse],
        today: Callable[[], pendulum.Date],
        notifiers: Sequence[channels.Notifier],
    ) -> None:
        self.sessions = sessions
        self.data = data
        self.today = today
        self.notifiers = list(notifiers)

    def __call__(self, pipeline: models.Pipeline) -> None:
        if pipeline.source not in CHECKED_AFTER:
            return
        try:
            with self.sessions() as session:
                rules = store.AlertStore(session).rules()
                if not any(rule.enabled for rule in rules):
                    return
                fired = run_checks(session, self.data(), self.today())
            sent, delivered = send(fired, rules, self.notifiers)
        except Exception:
            log.exception("Alert check after %r failed", pipeline.name)
            return
        log.info(
            "Alert check after %r: %d fired, %d sent (%s)",
            pipeline.name,
            len(fired),
            sent,
            ", ".join(delivered) or "no channel",
        )


def for_email(session: sqlmodel.Session) -> list[models.AlertEventRead]:
    """The alerts of the last week from rules listed in the email, for the weekly summary."""
    alerts = store.AlertStore(session)
    emailed = {rule.id for rule in alerts.rules() if rule.email}
    since = pendulum.now("UTC").subtract(days=RECENT_DAYS)
    return [event for event in alerts.events(since=since) if event.rule_id in emailed]
