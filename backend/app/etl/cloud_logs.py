"""Links from a run to its log lines in Google Cloud's Logs Explorer.

A run in a Cloud Run job links to that execution's logs; a run inside the admin service links
to the service's logs over the run's time window (the service logs other requests too).
Elsewhere (a laptop) there is no link: the logs are in ``data/logs/app.log``.
"""

import urllib.parse

import pendulum

from app import config

CONSOLE = "https://console.cloud.google.com/logs/query"
# Log lines are stamped when written, a little before or after the run's own timestamps.
MARGIN = pendulum.duration(minutes=1)


def log_filter(settings: config.Settings) -> str | None:
    if settings.cloud_run_execution:
        return (
            'resource.type="cloud_run_job" AND '
            f'labels."run.googleapis.com/execution_name"="{settings.cloud_run_execution}"'
        )
    if settings.k_service:
        return (
            'resource.type="cloud_run_revision" AND '
            f'resource.labels.service_name="{settings.k_service}"'
        )
    return None


def timestamp(moment: pendulum.DateTime) -> str:
    return moment.in_timezone("UTC").format("YYYY-MM-DD[T]HH:mm:ss[Z]")


def logs_url(
    start: pendulum.DateTime, end: pendulum.DateTime, settings: config.Settings | None = None
) -> str | None:
    """The Logs Explorer page for this process's logs between ``start`` and ``end``."""
    settings = settings or config.get_settings()
    query = log_filter(settings)
    if query is None or not settings.google_cloud_project:
        return None
    window = f"{timestamp(start - MARGIN)}/{timestamp(end + MARGIN)}"
    quoted = urllib.parse.quote
    return (
        f"{CONSOLE};query={quoted(query, safe='')};timeRange={quoted(window, safe='')}"
        f"?project={quoted(settings.google_cloud_project, safe='')}"
    )
