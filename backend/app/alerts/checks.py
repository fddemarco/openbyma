"""Run the alert checks with everything they read from the app database and the
warehouse, and send the alerts that fired."""

import logging
from collections.abc import Sequence

import pendulum
import pydantic
import sqlmodel

from app import holdings, instruments, models, strategies, summary, users, warehouse
from app.alerts import channels, evaluator, store

log = logging.getLogger(__name__)

RECENT_DAYS = 7


def tracker_for(
    session: sqlmodel.Session,
    data: warehouse.Warehouse,
    user_id: int,
    recent_days: int = RECENT_DAYS,
) -> instruments.InstrumentTracker:
    """A user's My instruments with their alert rules and the alerts of the last
    ``recent_days``."""
    alerts = store.AlertStore(session, user_id)
    return instruments.InstrumentTracker(
        data,
        holdings.load_book(session, user_id),
        instruments.WatchlistStore(session, user_id).all(),
        list(session.exec(sqlmodel.select(models.CedearMapping)).all()),
        alerts.rules(),
        alerts.events(since=pendulum.now("UTC").subtract(days=recent_days)),
    )


class StrategyChecker:
    """The live track of a saved strategy; replays are set up on first use only."""

    def __init__(
        self,
        session: sqlmodel.Session,
        data: warehouse.Warehouse,
        today: pendulum.Date,
        user_id: int,
    ) -> None:
        self.session = session
        self.user_id = user_id
        self.data = data
        self.today = today
        self.incubator: strategies.Incubator | None = None
        self.started: dict[str, pendulum.Date] = {}

    def setup(self) -> strategies.Incubator:
        if self.incubator is None:
            mapping = list(self.session.exec(sqlmodel.select(models.CedearMapping)).all())
            book = holdings.load_book(self.session, self.user_id)
            thresholds = summary.TemplateStore(self.session, self.user_id).load().criteria.portfolio
            review = holdings.PortfolioReviewer(self.data, mapping, self.today).review(
                book, thresholds
            )
            replayer = strategies.Replayer(
                strategies.Backtester(self.data, self.today),
                strategies.StrategyStore(self.session, self.user_id).all(),
                lambda strategy: strategies.resolve(strategy, review, mapping),
                benchmark=book.policy.benchmark,
            )
            incubations = strategies.IncubationStore(self.session, self.user_id)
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
        strategy = strategies.StrategyStore(self.session, self.user_id).get(key)
        if strategy is None:
            return None
        incubator = self.setup()
        return incubator.evaluate(strategy, self.started.get(key))


def run_checks(
    session: sqlmodel.Session, data: warehouse.Warehouse, today: pendulum.Date, user_id: int
) -> list[models.AlertEventRead]:
    """Check one user's enabled rules; returns the alerts that fired."""
    judge = evaluator.AlertEvaluator(
        tracker_for(session, data, user_id), StrategyChecker(session, data, today, user_id)
    )
    return store.AlertStore(session, user_id).check(judge)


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


class UserCheck(pydantic.BaseModel):
    user_id: int
    fired: int
    sent: int
    channels: list[str]


def check_everyone(
    session: sqlmodel.Session,
    data: warehouse.Warehouse,
    today: pendulum.Date,
    outbox: channels.Outbox | None,
) -> list[UserCheck]:
    """Check every user's alerts after a load, and send what fires to where each user asked
    (``outbox`` None: check only). One user's failure is logged and doesn't stop the rest."""
    results: list[UserCheck] = []
    for user in users.UserStore(session).all():
        user_id = models.require_id(user)
        try:
            rules = store.AlertStore(session, user_id).rules()
            if not any(rule.enabled for rule in rules):
                continue
            fired = run_checks(session, data, today, user_id)
            notifiers = outbox.for_user(user) if outbox is not None else []
            sent, delivered = send(fired, rules, notifiers) if notifiers else (0, [])
        except Exception:
            session.rollback()
            log.exception("Alert check for user %d failed", user_id)
            continue
        log.info(
            "Alert check for user %d: %d fired, %d sent (%s)",
            user_id,
            len(fired),
            sent,
            ", ".join(delivered) or "no channel",
        )
        results.append(UserCheck(user_id=user_id, fired=len(fired), sent=sent, channels=delivered))
    return results


def for_email(session: sqlmodel.Session, user_id: int) -> list[models.AlertEventRead]:
    """A user's alerts of the last week from rules listed in the email, for their summary."""
    alerts = store.AlertStore(session, user_id)
    emailed = {rule.id for rule in alerts.rules() if rule.email}
    since = pendulum.now("UTC").subtract(days=RECENT_DAYS)
    return [event for event in alerts.events(since=since) if event.rule_id in emailed]
