"""Who may use the admin app: whoever IAP lets in, which is the admin role."""

import fastapi

from app import identity


def require_admin(
    caller: identity.Identity = fastapi.Depends(identity.current_identity),
) -> identity.Identity:
    """FastAPI dependency on every admin route: the verified caller; 401 without one.

    Being an admin is an IAM role, IAP's HTTPS resource accessor on the admin service
    (Terraform's ``admin_access``, users or Google Groups), so the app keeps no list of its
    own. What it does check is IAP's signed header, against this service's own audience: a
    request that didn't pass the admin app's IAP has no valid token. On your laptop
    (AUTH_MODE=local) the one local user is the admin.
    """
    return caller
