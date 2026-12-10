"""Run the alert checks with everything they read from the app database and the
warehouse, and email the alerts that fired."""

import pendulum
import sqlmodel

from app import holdings, instruments, models, strategies, summary, warehouse
from app.alerts import evaluator, notify, store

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
            self.incubator = strategies.Incubator(replayer)
            self.started = strategies.IncubationStore(self.session).started()
        return self.incubator

    def __call__(self, key: str) -> strategies.Incubation | None:
        strategy = strategies.StrategyStore(self.session).get(key)
        if strategy is None or strategy.builtin:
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
    mailer: summary.Mailer,
    recipients: list[str],
    app_url: str | None = None,
) -> int:
    """Email the alerts of rules with ``email`` on; returns how many were sent."""
    emailed = {rule.id for rule in rules if rule.email}
    chosen = [event for event in events if event.rule_id in emailed]
    if not chosen or not recipients:
        return 0
    rendered = notify.render(chosen, app_url)
    mailer.send(rendered.subject, rendered.html, rendered.text, recipients)
    return len(chosen)


def for_email(session: sqlmodel.Session) -> list[models.AlertEventRead]:
    """The alerts of the last week from rules listed in the email, for the weekly summary."""
    alerts = store.AlertStore(session)
    emailed = {rule.id for rule in alerts.rules() if rule.email}
    since = pendulum.now("UTC").subtract(days=RECENT_DAYS)
    return [event for event in alerts.events(since=since) if event.rule_id in emailed]
