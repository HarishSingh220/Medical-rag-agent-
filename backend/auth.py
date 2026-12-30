"""Authentication identity helpers for Streamlit OIDC and local development."""
from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping


class AuthenticationRequired(RuntimeError):
    """Raised when production mode has no authenticated OIDC identity."""


def resolve_owner_id(
    claims: Mapping[str, object] | None = None,
    *,
    app_env: str | None = None,
    dev_user_id: str | None = None,
) -> str:
    """Return a non-PII stable owner ID, failing closed outside development."""
    environment = (app_env or os.getenv("APP_ENV", "production")).strip().lower()
    if environment in {"development", "dev", "local", "test"}:
        local_id = dev_user_id or os.getenv("DEV_USER_ID", "local-dev-user")
        if not local_id.strip():
            raise ValueError("DEV_USER_ID cannot be empty")
        return f"dev:{local_id.strip()}"

    if not claims or claims.get("is_logged_in") is not True:
        raise AuthenticationRequired("Sign in is required")

    subject = claims.get("sub")
    issuer = claims.get("iss")
    if not isinstance(subject, str) or not subject.strip():
        raise AuthenticationRequired("The identity provider did not return a subject claim")
    if not isinstance(issuer, str) or not issuer.strip():
        raise AuthenticationRequired("The identity provider did not return an issuer claim")

    digest = hashlib.sha256(f"{issuer.strip()}|{subject.strip()}".encode("utf-8")).hexdigest()
    return f"oidc:{digest}"
