import functools
import pathlib
from typing import Literal

import pydantic
import pydantic_settings

BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(pydantic_settings.BaseSettings):
    model_config = pydantic_settings.SettingsConfigDict(
        env_file=PROJECT_DIR / ".env", extra="ignore"
    )

    data_dir: pathlib.Path = PROJECT_DIR / "data"
    # The warehouse (DuckDB file, snapshot copy, dlt state); unset: DATA_DIR. The local user
    # app keeps its own copy, since DuckDB allows one process per file.
    warehouse_dir: pathlib.Path | None = None
    cors_origins: list[str] = ["http://localhost:5173"]
    log_level: str = "INFO"
    # Where `make trackio` serves the experiment dashboard; the Portfolio page links to it.
    trackio_url: str = "http://localhost:7860"
    # App state (pipelines, runs, CEDEAR mapping). Unset: SQLite in DATA_DIR. In production a
    # Neon Postgres URL, shared by the local app, the Cloud Run app and the weekly job.
    database_url: str | None = None
    # Private GCS bucket (and object prefix) that holds the warehouse tables as Parquet. Wins
    # over HF_DATASET when both are set.
    gcs_bucket: str | None = None
    gcs_prefix: str = "snapshot"
    # The weekly Cloud Run job the app starts for recovery runs:
    # projects/<project>/locations/<region>/jobs/<job>. Wins over GITHUB_DISPATCH_TOKEN.
    weekly_job: str | None = None
    # The Cloud Run job that runs each load started from the admin app (a pipeline's Run or
    # Recover, the daily chain), one execution per run, so Google stops it at its timeout and
    # scaling the admin app to zero can't kill it. Unset: loads run inside the API process.
    run_job: str | None = None
    # How long one run may take. On Cloud Run, the run job's task timeout (Terraform sets
    # both); everywhere, a run unfinished this long (plus STALE_GRACE) is marked failed.
    run_timeout_minutes: int = pydantic.Field(30, ge=1)
    # On Cloud Run: the built frontend served at /, and the snapshot restored at startup
    # (the container's disk starts empty).
    static_dir: pathlib.Path | None = None
    restore_on_startup: bool = False
    # Private Hugging Face dataset that holds the warehouse tables as Parquet.
    hf_dataset: str | None = None
    hf_token: str | None = None
    # Lets the app start the weekly workflow for recovery runs (fine-grained token with
    # "Actions: read and write" on the repository).
    github_dispatch_token: str | None = None
    github_repository: str = "fddemarco/openbyma"
    github_workflow: str = "weekly.yml"
    # Gmail account that sends the weekly summary and alert emails, with an app password (not
    # the account password). Each user picks their recipients in Settings.
    gmail_user: str | None = None
    gmail_app_password: str | None = None
    # Telegram bot that posts the alerts that fire (token from @BotFather); each user sets
    # the chat it posts to in Settings.
    telegram_bot_token: str | None = None
    # Who is signed in. "local": everyone is LOCAL_USER_EMAIL (your laptop, never deployed).
    # "iap": the Google account in the IAP header, verified against IAP_AUDIENCE.
    auth_mode: Literal["local", "iap"] = "local"
    iap_audience: str | None = None
    local_user_email: str = "owner@localhost"
    # Set by Cloud Run; the apps refuse to start in local mode there.
    k_service: str | None = None
    # Set by Cloud Run in a job's tasks: the execution whose logs a run's link opens.
    cloud_run_execution: str | None = None
    # The Google Cloud project, for links to a run's logs (set by Terraform on Cloud Run).
    google_cloud_project: str | None = None
    # A folder that stands in for the snapshot bucket, so the local user app can restore
    # what the local admin app pushed. GCS_BUCKET and HF_DATASET win over it.
    snapshot_folder: pathlib.Path | None = None
    # Public address of the web app; the weekly email links rules and strategies to it.
    app_url: str | None = None
    # When the API runs the daily chain (BYMA candles, dbt build, indicators) on BYMA trading
    # days, as HH:MM in Buenos Aires (e.g. 18:30, after the 17:00 close). Empty: never.
    daily_run_at: str | None = None

    @pydantic.field_validator("daily_run_at")
    @classmethod
    def _check_time(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        hours, _, minutes = value.strip().partition(":")
        if not (hours.isdigit() and minutes.isdigit() and int(hours) < 24 and int(minutes) < 60):
            raise ValueError(f"DAILY_RUN_AT must be HH:MM, got {value!r}")
        return f"{int(hours):02d}:{int(minutes):02d}"

    @pydantic.field_validator("data_dir", "warehouse_dir")
    @classmethod
    def _resolve_relative_to_project(cls, value: pathlib.Path | None) -> pathlib.Path | None:
        if value is None or value.is_absolute():
            return value
        return (PROJECT_DIR / value).resolve()

    @pydantic.field_validator("snapshot_folder")
    @classmethod
    def _resolve_folder(cls, value: pathlib.Path | None) -> pathlib.Path | None:
        if value is None or value.is_absolute():
            return value
        return (PROJECT_DIR / value).resolve()

    def legacy_owner(self) -> str | None:
        """Who gets the rows saved before the app had users on start: the local user of a local
        SQLite file. On a shared database (Neon) nobody does: a laptop that starts first must
        not hand the data to its local user, so they wait for ``scripts.users claim``."""
        local_file = self.auth_mode == "local" and not self.database_url
        return self.local_user_email.strip().lower() if local_file else None

    def sqlite_path(self) -> pathlib.Path:
        return self.data_dir / "app.sqlite"

    def app_database_url(self) -> str:
        """SQLAlchemy URL of the app database (``postgresql://`` gets the psycopg driver)."""
        if not self.database_url:
            return f"sqlite:///{self.sqlite_path()}"
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url.removeprefix(prefix)
        return self.database_url

    def warehouse_root(self) -> pathlib.Path:
        return self.warehouse_dir or self.data_dir

    def snapshot_dir(self) -> pathlib.Path:
        """Local copy of the published snapshot (Parquet per table)."""
        return self.warehouse_root() / "snapshot"

    def duckdb_path(self) -> pathlib.Path:
        return self.warehouse_root() / "warehouse.duckdb"

    def dlt_dir(self) -> pathlib.Path:
        return self.warehouse_root() / "dlt"

    def trackio_dir(self) -> pathlib.Path:
        return self.data_dir / "trackio"


@functools.lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.warehouse_root().mkdir(parents=True, exist_ok=True)
    return settings
