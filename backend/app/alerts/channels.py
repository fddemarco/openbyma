"""Where fired alerts are sent: email (the summary's Gmail account) and a Telegram chat."""

import logging
from collections.abc import Sequence
from typing import Protocol

import httpx

from app import models, summary, users
from app.alerts import notify

log = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"
# Telegram rejects longer messages.
TELEGRAM_LIMIT = 4096


class Notifier(Protocol):
    def channel(self) -> str:
        """Short name shown in the UI ("email", "telegram")."""
        ...

    def send(self, events: list[models.AlertEventRead]) -> None: ...


class EmailNotifier:
    def __init__(
        self, mailer: summary.Mailer, recipients: Sequence[str], app_url: str | None = None
    ) -> None:
        self.mailer = mailer
        self.recipients = list(recipients)
        self.app_url = app_url

    def channel(self) -> str:
        return "email"

    def send(self, events: list[models.AlertEventRead]) -> None:
        rendered = notify.render(events, self.app_url)
        self.mailer.send(rendered.subject, rendered.html, rendered.text, self.recipients)


class TelegramNotifier:
    """Posts the alerts' plain-text email to one chat through a bot (``sendMessage``)."""

    def __init__(
        self,
        token: str,
        chat_id: str,
        app_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.token = token
        self.chat_id = chat_id
        self.app_url = app_url
        self.client = client or httpx.Client(timeout=20)

    def channel(self) -> str:
        return "telegram"

    def send(self, events: list[models.AlertEventRead]) -> None:
        text = notify.render(events, self.app_url).text
        if len(text) > TELEGRAM_LIMIT:
            text = text[: TELEGRAM_LIMIT - 4].rstrip() + "\n..."
        response = self.client.post(
            f"{TELEGRAM_API}/bot{self.token}/sendMessage",
            json={"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True},
        )
        if response.is_error:
            # The URL holds the bot token: report the status and Telegram's reason only.
            raise RuntimeError(f"Telegram answered {response.status_code}: {response.text[:200]}")


def configured(
    mailer: summary.Mailer | None,
    recipients: Sequence[str],
    telegram_token: str | None,
    telegram_chat_id: str | None,
    app_url: str | None = None,
) -> list[Notifier]:
    """The channels whose settings are present."""
    notifiers: list[Notifier] = []
    if mailer is not None and recipients:
        notifiers.append(EmailNotifier(mailer, recipients, app_url))
    if telegram_token and telegram_chat_id:
        notifiers.append(TelegramNotifier(telegram_token, telegram_chat_id, app_url))
    return notifiers


class Outbox(Protocol):
    def for_user(self, user: models.User) -> list[Notifier]:
        """The channels that reach this user."""
        ...


class Channels:
    """The app's senders (the Gmail account, the Telegram bot), sending to where each user
    asked in Settings."""

    def __init__(
        self,
        mailer: summary.Mailer | None,
        telegram_token: str | None,
        app_url: str | None = None,
    ) -> None:
        self.mailer = mailer
        self.telegram_token = telegram_token
        self.app_url = app_url

    def for_user(self, user: models.User) -> list[Notifier]:
        return configured(
            self.mailer,
            users.recipients(user),
            self.telegram_token,
            user.telegram_chat_id,
            self.app_url,
        )


def deliver(events: list[models.AlertEventRead], notifiers: Sequence[Notifier]) -> list[str]:
    """Send ``events`` through every notifier; returns the channels that took them.

    A failing channel is logged and skipped, so one broken setting doesn't silence the rest.
    """
    delivered: list[str] = []
    if not events:
        return delivered
    for notifier in notifiers:
        try:
            notifier.send(events)
        except Exception as exc:
            log.warning("Alerts not sent by %s: %s", notifier.channel(), exc)
            continue
        delivered.append(notifier.channel())
    return delivered
