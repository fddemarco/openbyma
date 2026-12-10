"""Identity Aware Proxy: verify the signed header IAP adds to each request it lets through.

IAP already turns away accounts outside its allow-list. Verifying its JWT here also stops a
request that reached the service some other way, or that set the plain email headers itself.
"""

import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import Protocol

import httpx
from google.auth import exceptions as google_exceptions
from google.auth import jwt

from app.identity import authenticators

log = logging.getLogger(__name__)

ASSERTION_HEADER = "x-goog-iap-jwt-assertion"
ISSUER = "https://cloud.google.com/iap"
PUBLIC_KEYS_URL = "https://www.gstatic.com/iap/verify/public_key"
KEYS_MAX_AGE_SECONDS = 3600
CLOCK_SKEW_SECONDS = 30


def audience_for(project_number: str, region: str, service: str) -> str:
    """The ``aud`` IAP puts in the JWT for a Cloud Run service it fronts directly."""
    return f"/projects/{project_number}/locations/{region}/services/{service}"


class KeySource(Protocol):
    def keys(self, refresh: bool = False) -> Mapping[str, str]:
        """IAP's public keys (PEM) by key id; ``refresh`` fetches them again."""
        ...


def fetch_public_keys() -> Mapping[str, str]:
    response = httpx.get(PUBLIC_KEYS_URL, timeout=10)
    response.raise_for_status()
    found: dict[str, str] = response.json()
    return found


class GooglePublicKeys:
    """IAP's public keys, fetched at most once an hour unless a token names an unknown key."""

    def __init__(
        self,
        fetch: Callable[[], Mapping[str, str]] = fetch_public_keys,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fetch = fetch
        self.clock = clock
        self.cached: Mapping[str, str] = {}
        self.fetched_at: float | None = None
        self.lock = threading.Lock()

    def keys(self, refresh: bool = False) -> Mapping[str, str]:
        with self.lock:
            stale = self.fetched_at is None or self.clock() - self.fetched_at > KEYS_MAX_AGE_SECONDS
            if refresh or stale:
                self.cached = self.fetch()
                self.fetched_at = self.clock()
            return self.cached


class IapAuthenticator:
    def __init__(self, audience: str, public_keys: KeySource) -> None:
        if not audience:
            raise ValueError("IAP_AUDIENCE is required when AUTH_MODE is iap")
        self.audience = audience
        self.public_keys = public_keys

    def identify(self, headers: Mapping[str, str]) -> authenticators.Identity:
        token = headers.get(ASSERTION_HEADER)
        if not token:
            raise authenticators.AuthenticationError("No IAP assertion on the request")
        claims = self.verify(token)
        email = claims.get("email")
        if claims.get("iss") != ISSUER or not isinstance(email, str) or not email:
            raise authenticators.AuthenticationError("The IAP assertion names no account")
        subject = claims.get("sub")
        return authenticators.Identity(
            email=email.strip().lower(), subject=subject if isinstance(subject, str) else None
        )

    def verify(self, token: str) -> Mapping[str, object]:
        try:
            key_id = jwt.decode_header(token).get("kid")
        except (ValueError, google_exceptions.GoogleAuthError) as error:
            raise authenticators.AuthenticationError(f"Malformed IAP assertion: {error}") from error
        keys = self.public_keys.keys()
        if key_id not in keys:
            keys = self.public_keys.keys(refresh=True)
        try:
            claims: Mapping[str, object] = jwt.decode(
                token,
                certs=keys,
                audience=self.audience,
                clock_skew_in_seconds=CLOCK_SKEW_SECONDS,
            )
        except (ValueError, google_exceptions.GoogleAuthError) as error:
            log.debug("Rejected IAP assertion: %s", error)
            raise authenticators.AuthenticationError(f"Invalid IAP assertion: {error}") from error
        return claims
