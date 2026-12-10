"""The users of the user app, and where their alerts and summary go."""

import logging

import sqlmodel

from app import db, identity, models

log = logging.getLogger(__name__)


class AccountMismatchError(Exception):
    """The address belongs to a different Google account than the one that first used it."""


def clean_addresses(addresses: list[str]) -> list[str]:
    return list(dict.fromkeys(address.strip() for address in addresses if address.strip()))


class UserStore:
    def __init__(self, session: sqlmodel.Session) -> None:
        self.session = session

    def by_email(self, email: str) -> models.User | None:
        query = sqlmodel.select(models.User).where(models.User.email == email.strip().lower())
        return self.session.exec(query).first()

    def all(self) -> list[models.User]:
        return list(
            self.session.exec(sqlmodel.select(models.User).order_by(sqlmodel.col(models.User.id)))
        )

    def ensure(self, email: str) -> models.User:
        """The user with this address, created if new."""
        row = self.by_email(email)
        if row is None:
            row = models.User(email=email.strip().lower())
            self.session.add(row)
            self.session.commit()
            self.session.refresh(row)
            log.info("New user %d", models.require_id(row))
        return row

    def sign_in(self, caller: identity.Identity) -> models.User:
        """The caller's user, created on first sign-in.

        The first Google account id seen for an address is kept: a later account with the
        same address (deleted and created again) does not inherit the data.
        """
        row = self.ensure(caller.email)
        if caller.subject is None:
            return row
        if row.subject is None:
            row.subject = caller.subject
            self.session.add(row)
            self.session.commit()
            self.session.refresh(row)
        elif row.subject != caller.subject:
            raise AccountMismatchError(f"{caller.email} belongs to another Google account")
        return row

    def save_settings(
        self, row: models.User, changes: models.UserSettingsUpdate
    ) -> models.UserRead:
        chat = (changes.telegram_chat_id or "").strip()
        row.telegram_chat_id = chat or None
        row.email_recipients = clean_addresses(changes.email_recipients)
        row.weekly_summary = changes.weekly_summary
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return read(row)


def read(row: models.User) -> models.UserRead:
    return models.UserRead.model_validate(row)


def recipients(row: models.User) -> list[str]:
    """Where this user's emails go: the addresses they chose, else their sign-in address."""
    return clean_addresses(row.email_recipients) or [row.email]


def claim_legacy_rows(session: sqlmodel.Session, owner_email: str | None) -> int:
    """Give the rows saved before the app had users to ``owner_email`` (created if new)."""
    if not owner_email:
        return 0
    owner = UserStore(session).ensure(owner_email)
    return db.claim_unowned(session, models.require_id(owner))
