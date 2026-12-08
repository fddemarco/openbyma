"""Send the summary by email. Gmail needs an app password (Google account -> Security ->
2-Step Verification -> App passwords); the account password does not work over SMTP."""

import email.message
import smtplib
import ssl
from collections.abc import Sequence
from typing import Protocol


class Mailer(Protocol):
    def send(self, subject: str, html: str, text: str, recipients: Sequence[str]) -> None: ...


class GmailMailer:
    def __init__(
        self, user: str, app_password: str, host: str = "smtp.gmail.com", port: int = 465
    ) -> None:
        self.user = user
        self.app_password = app_password
        self.host = host
        self.port = port

    def send(self, subject: str, html: str, text: str, recipients: Sequence[str]) -> None:
        message = email.message.EmailMessage()
        message["Subject"] = subject
        message["From"] = self.user
        message["To"] = ", ".join(recipients)
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(self.host, self.port, context=context, timeout=30) as server:
            server.login(self.user, self.app_password)
            server.send_message(message)


def recipients_from(user: str | None, configured: Sequence[str]) -> list[str]:
    """Configured recipients, or the sending account itself."""
    return list(configured) or ([user] if user else [])
