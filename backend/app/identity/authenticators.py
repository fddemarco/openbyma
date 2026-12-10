"""Who is calling: the Google account IAP signed in, or the one local user."""

from collections.abc import Mapping
from typing import Protocol

import pydantic


class Identity(pydantic.BaseModel):
    email: str = pydantic.Field(description="Lowercase sign-in address")
    subject: str | None = pydantic.Field(
        default=None, description="The account's stable id (IAP's ``sub``)"
    )


class AuthenticationError(Exception):
    """The request carries no identity this app accepts."""


class Authenticator(Protocol):
    def identify(self, headers: Mapping[str, str]) -> Identity:
        """The caller of a request with these headers; raises ``AuthenticationError``."""
        ...


class LocalAuthenticator:
    """Everyone is the same user: for the app on your own laptop, never deployed."""

    def __init__(self, email: str) -> None:
        self.email = email.strip().lower()

    def identify(self, headers: Mapping[str, str]) -> Identity:
        return Identity(email=self.email)
