"""Records optimizer runs as trackio experiments (local, in DATA_DIR/trackio)."""

import logging
import os
import threading
from pathlib import Path
from typing import Protocol

import pendulum

from app.portfolio import models

log = logging.getLogger(__name__)

PROJECT = "openbyma-portfolio"


class ExperimentTracker(Protocol):
    def record(
        self, request: models.PortfolioRequest, result: models.PortfolioResult
    ) -> models.ExperimentRef | None: ...


class NullTracker:
    def record(
        self, request: models.PortfolioRequest, result: models.PortfolioResult
    ) -> models.ExperimentRef | None:
        return None


class TrackioTracker:
    """One trackio run per strategy, grouped per optimizer run.

    Config holds the request and the universe; metrics are the backtest figures, and
    the equity curve is logged step by step so the dashboard can compare strategies.
    """

    def __init__(self, directory: Path, dashboard_url: str, project: str = PROJECT) -> None:
        self.directory = directory
        self.dashboard_url = dashboard_url
        self.project = project
        # trackio keeps the current run in module state.
        self._lock = threading.Lock()

    def record(
        self, request: models.PortfolioRequest, result: models.PortfolioResult
    ) -> models.ExperimentRef | None:
        os.environ["TRACKIO_DIR"] = str(self.directory)
        # trackio reads TRACKIO_DIR once, when it is first imported.
        import trackio
        from trackio import utils

        if self.directory != utils.TRACKIO_DIR:
            log.warning(
                "trackio already writes to %s, not %s (it was imported earlier)",
                utils.TRACKIO_DIR,
                self.directory,
            )

        group = pendulum.now("UTC").format("YYYYMMDD-HHmmss")
        config = {
            **request.model_dump(mode="json"),
            "tickers": [ticker.symbol for ticker in result.universe if ticker.included],
            "start": result.start.isoformat(),
            "end": result.end.isoformat(),
        }
        with self._lock:
            for strategy in result.strategies:
                trackio.init(
                    project=self.project,
                    name=f"{group}-{strategy.strategy}",
                    group=group,
                    config={**config, "strategy": strategy.strategy.value},
                    embed=False,
                )
                for step, point in enumerate(strategy.equity):
                    trackio.log({"equity": point.value}, step=step)
                if strategy.metrics:
                    trackio.log(
                        {
                            f"final/{name}": value
                            for name, value in strategy.metrics.model_dump().items()
                        }
                    )
                trackio.finish()
        return models.ExperimentRef(
            project=self.project, group=group, dashboard_url=self.dashboard_url
        )
