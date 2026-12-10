"""Rule-based alerts on My instruments and saved strategies: what to watch (with presets
from the summary, portfolio and strategy rules), the checks, and the email."""

from app.alerts.catalog import (
    CONDITIONS,
    INFO,
    PRESETS,
    ConditionInfo,
    Preset,
    default_name,
    value_text,
)
from app.alerts.checks import (
    RECENT_DAYS,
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
    "CONDITIONS",
    "INFO",
    "PRESETS",
    "RECENT_DAYS",
    "AlertEvaluator",
    "AlertStore",
    "ConditionInfo",
    "Fired",
    "Preset",
    "Reading",
    "StrategyChecker",
    "default_name",
    "for_email",
    "read",
    "read_strategy",
    "render",
    "run_checks",
    "send",
    "tracker_for",
    "value_text",
]
