"""Who may use the admin app: only the addresses in ADMIN_EMAILS."""

import fastapi

from app import config, identity


def require_admin(
    caller: identity.Identity = fastapi.Depends(identity.current_identity),
) -> identity.Identity:
    """FastAPI dependency on every admin route: the caller, if an admin; else 403.

    On your laptop (AUTH_MODE=local) the one local user is the admin. Deployed, IAP's
    allow-list already turned everyone else away; this check holds even if that list is
    widened by mistake.
    """
    settings = config.get_settings()
    if settings.auth_mode == "local":
        return caller
    if caller.email not in settings.admin_emails:
        raise fastapi.HTTPException(403, f"{caller.email} is not an admin")
    return caller
