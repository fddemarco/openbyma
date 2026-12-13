"""IAP's signed header: what the apps accept as a signed-in Google account."""

from collections.abc import Mapping

import pendulum
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from google.auth import crypt, jwt

from app import config, identity

AUDIENCE = identity.audience_for("123", "us-east1", "openbyma")


class Keys:
    """An IAP signing key of our own, and its public half by key id."""

    def __init__(self, key_id: str = "k1") -> None:
        private = ec.generate_private_key(ec.SECP256R1())
        pem = private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self.signer = crypt.ES256Signer.from_string(pem, key_id)
        self.public = {
            key_id: private.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode()
        }

    def token(self, **claims: object) -> str:
        now = int(pendulum.now("UTC").timestamp())
        payload: dict[str, object] = {
            "iss": identity.ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + 600,
            "sub": "accounts.google.com:42",
            "email": "Ana@Example.com",
            **claims,
        }
        return jwt.encode(self.signer, payload).decode()


class FixedKeys:
    def __init__(self, *found: Mapping[str, str]) -> None:
        self.found = list(found)
        self.fetches = 0

    def keys(self, refresh: bool = False) -> Mapping[str, str]:
        if refresh or not self.fetches:
            self.fetches += 1
        return self.found[min(self.fetches, len(self.found)) - 1]


def headers(token: str) -> dict[str, str]:
    return {identity.ASSERTION_HEADER: token}


def test_a_valid_assertion_names_the_account() -> None:
    keys = Keys()
    check = identity.IapAuthenticator(AUDIENCE, FixedKeys(keys.public))
    caller = check.identify(headers(keys.token()))
    assert caller == identity.Identity(email="ana@example.com", subject="accounts.google.com:42")


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": identity.audience_for("123", "us-east1", "openbyma-admin")},
        {"iss": "https://accounts.google.com"},
        {"exp": 1_000_000, "iat": 999_000},
        {"email": ""},
    ],
    ids=["other service", "not IAP", "expired", "no email"],
)
def test_assertions_for_another_service_or_from_elsewhere_are_refused(
    claims: dict[str, object],
) -> None:
    keys = Keys()
    check = identity.IapAuthenticator(AUDIENCE, FixedKeys(keys.public))
    with pytest.raises(identity.AuthenticationError):
        check.identify(headers(keys.token(**claims)))


def test_a_token_signed_by_another_key_or_missing_is_refused() -> None:
    check = identity.IapAuthenticator(AUDIENCE, FixedKeys(Keys().public))
    with pytest.raises(identity.AuthenticationError):
        check.identify(headers(Keys().token()))
    with pytest.raises(identity.AuthenticationError):
        check.identify({})
    with pytest.raises(identity.AuthenticationError):
        check.identify(headers("not-a-jwt"))
    with pytest.raises(identity.AuthenticationError):
        check.identify({"x-goog-authenticated-user-email": "accounts.google.com:ana@example.com"})


def test_a_new_signing_key_is_fetched_once() -> None:
    old, new = Keys("old"), Keys("new")
    keys = FixedKeys(old.public, new.public)
    check = identity.IapAuthenticator(AUDIENCE, keys)
    assert check.identify(headers(old.token())).email == "ana@example.com"
    assert check.identify(headers(new.token())).email == "ana@example.com"
    assert keys.fetches == 2


def test_public_keys_are_cached_for_an_hour() -> None:
    fetched: list[int] = []
    now = [0.0]

    def fetch() -> Mapping[str, str]:
        fetched.append(1)
        return {"k": "pem"}

    keys = identity.GooglePublicKeys(fetch, clock=lambda: now[0])
    keys.keys()
    now[0] = 3000
    keys.keys()
    assert len(fetched) == 1
    now[0] = 3700
    keys.keys()
    keys.keys(refresh=True)
    assert len(fetched) == 3


def test_iap_mode_needs_an_audience_and_local_mode_never_runs_on_cloud_run() -> None:
    with pytest.raises(ValueError):
        identity.authenticator_from(config.Settings(auth_mode="iap", iap_audience=None))
    with pytest.raises(identity.MisconfiguredError):
        identity.authenticator_from(config.Settings(auth_mode="local", k_service="openbyma"))
    local = identity.authenticator_from(config.Settings(local_user_email="Me@Example.com"))
    assert local.identify({}).email == "me@example.com"
    iap = identity.authenticator_from(config.Settings(auth_mode="iap", iap_audience=AUDIENCE))
    assert isinstance(iap, identity.IapAuthenticator)
