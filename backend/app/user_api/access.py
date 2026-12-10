"""Who may use the user app: anyone IAP lets in, each with their own data."""

import fastapi
import sqlmodel

from app import db, identity, models, users


def current_user(
    caller: identity.Identity = fastapi.Depends(identity.current_identity),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.User:
    """FastAPI dependency: the signed-in user, created on their first visit."""
    try:
        return users.UserStore(session).sign_in(caller)
    except users.AccountMismatchError as error:
        raise fastapi.HTTPException(403, str(error)) from error


def current_user_id(user: models.User = fastapi.Depends(current_user)) -> int:
    """FastAPI dependency: the signed-in user's id, which scopes every query of their data."""
    return models.require_id(user)
