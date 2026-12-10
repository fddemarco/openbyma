"""Rule-based alerts on My instruments and saved strategies: what to watch (with presets
from the summary, portfolio and strategy rules), the checks, and the email or Telegram."""

from app.alerts.catalog import (
    CONDITIONS,
    INFO,
    PRESETS,
    ConditionInfo,
    Preset,
    default_name,
    value_text,
)
from app.alerts.channels import (
    EmailNotifier,
    Notifier,
    TelegramNotifier,
    configured,
    deliver,
)
from app.alerts.checks import (
    CHECKED_AFTER,
    RECENT_DAYS,
    AfterLoadCheck,
    StrategyChecker,
    for_email,
    run_checks,
    send,
    tracker_for,
)
from app.alerts.evaluator import AlertEvaluator, Fired, Reading, read, read_strategy
from app.alerts.notify import render
from app.alerts.store import AlertStore

__all__ = [
    "CHECKED_AFTER",
    "CONDITIONS",
    "INFO",
    "PRESETS",
    "RECENT_DAYS",
    "AfterLoadCheck",
    "AlertEvaluator",
    "AlertStore",
    "ConditionInfo",
    "EmailNotifier",
    "Fired",
    "Notifier",
    "Preset",
    "Reading",
    "StrategyChecker",
    "TelegramNotifier",
    "configured",
    "default_name",
    "deliver",
    "for_email",
    "read",
    "read_strategy",
    "render",
    "run_checks",
    "send",
    "tracker_for",
    "value_text",
]
