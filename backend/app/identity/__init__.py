"""Who is calling the API: the Google account IAP signed in (deployed), or the one local user
(your laptop). Both apps use it; each decides what an identity may do."""

import fastapi

from app import config
from app.identity.authenticators import (
    AuthenticationError,
    Authenticator,
    Identity,
    LocalAuthenticator,
)
from app.identity.iap import (
    ASSERTION_HEADER,
    ISSUER,
    GooglePublicKeys,
    IapAuthenticator,
    KeySource,
    audience_for,
)


class MisconfiguredError(RuntimeError):
    pass


def authenticator_from(settings: config.Settings) -> Authenticator:
    if settings.auth_mode == "iap":
        return IapAuthenticator(settings.iap_audience or "", GooglePublicKeys())
    if settings.k_service:
        raise MisconfiguredError(
            "AUTH_MODE is local on Cloud Run: anyone IAP lets in would be the local user. "
            "Set AUTH_MODE=iap and IAP_AUDIENCE."
        )
    return LocalAuthenticator(settings.local_user_email)


_authenticator: Authenticator | None = None


def get_authenticator() -> Authenticator:
    """FastAPI dependency (one per process); tests override it."""
    global _authenticator
    if _authenticator is None:
        _authenticator = authenticator_from(config.get_settings())
    return _authenticator


def reset() -> None:
    """Forget the authenticator, so the next request reads the settings again (tests)."""
    global _authenticator
    _authenticator = None


def current_identity(
    request: fastapi.Request,
    authenticator: Authenticator = fastapi.Depends(get_authenticator),
) -> Identity:
    """FastAPI dependency: the caller, or 401."""
    try:
        return authenticator.identify(request.headers)
    except AuthenticationError as error:
        raise fastapi.HTTPException(401, str(error)) from error


__all__ = [
    "ASSERTION_HEADER",
    "ISSUER",
    "AuthenticationError",
    "Authenticator",
    "GooglePublicKeys",
    "IapAuthenticator",
    "Identity",
    "KeySource",
    "LocalAuthenticator",
    "MisconfiguredError",
    "audience_for",
    "authenticator_from",
    "current_identity",
    "get_authenticator",
    "reset",
]
