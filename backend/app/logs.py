"""Logging setup and per-run warning capture.

``configure_logging()`` sends app logs to stderr and to a rotating file
(``DATA_DIR/logs/app.log``). ``capture_warnings()`` collects WARNING+ records
from the ``app`` loggers while a pipeline runs, so they can be stored on the
``Run`` row and shown in the UI. A source marks data it could not load by
logging with ``extra=INCOMPLETE``; the run is then stored as ``partial``.
"""

import logging
import logging.handlers
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import override

from app.config import get_settings

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
APP_LOGGER = "app"
_HANDLER_NAME = "openbyma"

# Stored per run; a weekend run over every ticker should not flood the row.
MAX_RUN_WARNINGS = 100

# ``log.warning(..., extra=INCOMPLETE)``: some of the requested data was not loaded.
INCOMPLETE = {"incomplete": True}


def configure_logging(level: str | None = None) -> None:
    """Idempotent: safe to call from the app factory, the CLI and tests."""
    settings = get_settings()
    app_logger = logging.getLogger(APP_LOGGER)
    app_logger.setLevel((level or settings.log_level).upper())
    for handler in list(app_logger.handlers):
        if handler.get_name() == _HANDLER_NAME:
            app_logger.removeHandler(handler)
            handler.close()

    log_dir = settings.data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "app.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.set_name(_HANDLER_NAME)
    file_handler.setFormatter(logging.Formatter(FORMAT))
    app_logger.addHandler(file_handler)

    # Console output: one stderr handler on the root logger, unless a library
    # (e.g. dbt on import) already installed one, which would print twice.
    root = logging.getLogger()
    if not root.handlers:
        console = logging.StreamHandler()
        console.set_name(_HANDLER_NAME)
        console.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(console)
    if root.level == logging.NOTSET or root.level > logging.WARNING:
        root.setLevel(logging.WARNING)


class WarningCollector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.counts: dict[str, int] = {}
        self.incomplete = False

    @override
    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "incomplete", False):
            self.incomplete = True
        try:
            message = record.getMessage()
        except Exception:  # never let a bad log call break a run
            message = f"{record.msg}"
        self.counts[message] = self.counts.get(message, 0) + 1

    def messages(self) -> list[str]:
        messages = [f"{m} (x{n})" if n > 1 else m for m, n in self.counts.items()]
        if len(messages) > MAX_RUN_WARNINGS:
            dropped = len(messages) - MAX_RUN_WARNINGS + 1
            notice = f"... and {dropped} more warnings (see logs)"
            messages = [*messages[: MAX_RUN_WARNINGS - 1], notice]
        return messages


@dataclass
class RunLog:
    """What a run logged: its WARNING+ messages and whether data was left out."""

    warnings: list[str] = field(default_factory=list)
    incomplete: bool = False


@contextmanager
def capture_warnings() -> Generator[RunLog]:
    """Collect WARNING+ messages logged under ``app`` (from any thread).

    The messages are filled in when the block exits, deduplicated (``(xN)``
    suffix) and capped at ``MAX_RUN_WARNINGS``. ``incomplete`` is set when any
    of them was logged with ``extra=INCOMPLETE``. Runs are serialized by the
    runner, so everything logged in the window belongs to the current run.
    """
    collector = WarningCollector()
    result = RunLog()
    logger = logging.getLogger(APP_LOGGER)
    logger.addHandler(collector)
    try:
        yield result
    finally:
        logger.removeHandler(collector)
        result.warnings.extend(collector.messages())
        result.incomplete = collector.incomplete
