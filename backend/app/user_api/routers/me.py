"""The signed-in user, and where their alerts and summary go."""

import fastapi
import sqlmodel

from app import config, db, models, users
from app.user_api import access

router = fastapi.APIRouter(prefix="/me", tags=["me"])


class NotificationChannels(sqlmodel.SQLModel):
    model_config = models.SQLMODEL_READ_CONFIG

    email: bool = sqlmodel.Field(description="The app can send email (Gmail is set up)")
    telegram: bool = sqlmodel.Field(description="The app has a Telegram bot")


@router.get("")
def me(user: models.User = fastapi.Depends(access.current_user)) -> models.UserRead:
    return users.read(user)


@router.put("/settings")
def save_settings(
    changes: models.UserSettingsUpdate,
    user: models.User = fastapi.Depends(access.current_user),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.UserRead:
    for address in changes.email_recipients:
        if address.strip() and "@" not in address:
            raise fastapi.HTTPException(422, f"{address.strip()!r} is not an email address")
    return users.UserStore(session).save_settings(user, changes)


@router.get("/channels")
def channels() -> NotificationChannels:
    """Which senders the app has, so Settings can say what will reach you."""
    settings = config.get_settings()
    return NotificationChannels(
        email=bool(settings.gmail_user and settings.gmail_app_password),
        telegram=bool(settings.telegram_bot_token),
    )
