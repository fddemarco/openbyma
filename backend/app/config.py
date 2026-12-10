from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore")

    data_dir: Path = PROJECT_DIR / "data"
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
    # On Cloud Run: the built frontend served at /, and the snapshot restored at startup
    # (the container's disk starts empty).
    static_dir: Path | None = None
    restore_on_startup: bool = False
    # Private Hugging Face dataset that holds the warehouse tables as Parquet.
    hf_dataset: str | None = None
    hf_token: str | None = None
    # Lets the app start the weekly workflow for recovery runs (fine-grained token with
    # "Actions: read and write" on the repository).
    github_dispatch_token: str | None = None
    github_repository: str = "fddemarco/openbyma"
    github_workflow: str = "weekly.yml"
    # Gmail account that sends the weekly summary, with an app password (not the account
    # password). Recipients (comma-separated) default to the account itself.
    gmail_user: str | None = None
    gmail_app_password: str | None = None
    summary_recipients: Annotated[list[str], NoDecode] = []
    # Telegram bot that posts the alerts that fire (token from @BotFather) and the chat it
    # posts to (your user id, or a group's id).
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    # Public address of the web app; the weekly email links rules and strategies to it.
    app_url: str | None = None
    # When the API runs the daily chain (BYMA candles, dbt build, indicators) on BYMA trading
    # days, as HH:MM in Buenos Aires (e.g. 18:30, after the 17:00 close). Empty: never.
    daily_run_at: str | None = None

    @field_validator("daily_run_at")
    @classmethod
    def _check_time(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        hours, _, minutes = value.strip().partition(":")
        if not (hours.isdigit() and minutes.isdigit() and int(hours) < 24 and int(minutes) < 60):
            raise ValueError(f"DAILY_RUN_AT must be HH:MM, got {value!r}")
        return f"{int(hours):02d}:{int(minutes):02d}"

    @field_validator("data_dir")
    @classmethod
    def _resolve_relative_to_project(cls, value: Path) -> Path:
        return value if value.is_absolute() else (PROJECT_DIR / value).resolve()

    @field_validator("summary_recipients", mode="before")
    @classmethod
    def _split_addresses(cls, value: object) -> object:
        if isinstance(value, str):
            return [address.strip() for address in value.split(",") if address.strip()]
        return value

    def sqlite_path(self) -> Path:
        return self.data_dir / "app.sqlite"

    def app_database_url(self) -> str:
        """SQLAlchemy URL of the app database (``postgresql://`` gets the psycopg driver)."""
        if not self.database_url:
            return f"sqlite:///{self.sqlite_path()}"
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url.removeprefix(prefix)
        return self.database_url

    def snapshot_dir(self) -> Path:
        """Local copy of the published snapshot (Parquet per table)."""
        return self.data_dir / "snapshot"

    def duckdb_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    def trackio_dir(self) -> Path:
        return self.data_dir / "trackio"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
