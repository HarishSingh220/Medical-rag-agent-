"""Password authentication and signed, revocable sessions for the React API."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid

from backend.database import (
    create_user,
    create_auth_session,
    get_auth_session,
    get_user,
    get_user_by_email,
    revoke_auth_session,
)

PASSWORD_ITERATIONS = 390_000
TOKEN_TTL_SECONDS = 60 * 60 * 12


class InvalidCredentials(ValueError):
    pass


class EmailAlreadyRegistered(ValueError):
    pass


def _secret() -> bytes:
    secret = os.getenv("AUTH_SECRET", "").strip()
    if not secret:
        if os.getenv("APP_ENV", "development").lower() in {"development", "dev", "local"}:
            secret = "LOCAL-ONLY-CHANGE-ME-MEDASSIST-AUTH-SECRET"
        else:
            raise RuntimeError("AUTH_SECRET must be configured in production")
    if len(secret) < 32:
        raise RuntimeError("AUTH_SECRET must contain at least 32 characters")
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "$".join((
        "pbkdf2_sha256",
        str(PASSWORD_ITERATIONS),
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    ))


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_b64, digest_b64 = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def issue_session(user: dict) -> tuple[str, str, int]:
    now = int(time.time())
    expires_at = now + TOKEN_TTL_SECONDS
    session_id = uuid.uuid4().hex
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user["user_id"],
        "email": user["email"],
        "jti": session_id,
        "iat": now,
        "exp": expires_at,
        "iss": "medassist-research",
        "aud": "medassist-api",
    }
    signing_input = f"{_b64encode(json.dumps(header, separators=(',', ':')).encode())}.{_b64encode(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    token = f"{signing_input}.{_b64encode(signature)}"
    create_auth_session(session_id, user["user_id"], expires_at)
    return token, session_id, expires_at


def verify_session_token(token: str) -> dict:
    try:
        header_b64, payload_b64, signature_b64 = token.split(".", 2)
        signing_input = f"{header_b64}.{payload_b64}"
        expected = hmac.new(_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_b64)):
            raise InvalidCredentials("Invalid session")
        header = json.loads(_b64decode(header_b64))
        payload = json.loads(_b64decode(payload_b64))
        if header.get("alg") != "HS256" or payload.get("iss") != "medassist-research" or payload.get("aud") != "medassist-api":
            raise InvalidCredentials("Invalid session")
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise InvalidCredentials("Session expired")
        session = get_auth_session(str(payload.get("jti", "")))
        if not session or session["revoked"] or session["expires_at"] <= int(time.time()):
            raise InvalidCredentials("Session expired or revoked")
        if session["user_id"] != payload.get("sub"):
            raise InvalidCredentials("Invalid session")
        user = get_user(str(payload.get("sub", "")))
        if not user or user["is_active"] is not True:
            raise InvalidCredentials("Account unavailable")
        return {
            "user_id": user["user_id"],
            "owner_id": f"user:{user['user_id']}",
            "email": user["email"],
            "full_name": user["full_name"],
            "session_id": session["session_id"],
        }
    except InvalidCredentials:
        raise
    except Exception as exc:
        raise InvalidCredentials("Invalid session") from exc


def revoke_session(session_id: str) -> None:
    revoke_auth_session(session_id)


def register_user(email: str, password: str, full_name: str) -> dict:
    normalized_email = email.strip().lower()
    clean_name = full_name.strip()
    if not clean_name or len(clean_name) > 100:
        raise ValueError("Enter a name between 1 and 100 characters")
    if len(normalized_email) > 254 or "@" not in normalized_email or normalized_email.startswith("@") or normalized_email.endswith("@"):
        raise ValueError("Enter a valid email address")
    if len(password) < 10 or len(password) > 128:
        raise ValueError("Password must be between 10 and 128 characters")
    if not any(character.isalpha() for character in password) or not any(character.isdigit() for character in password):
        raise ValueError("Password must contain at least one letter and one number")
    try:
        return create_user(normalized_email, clean_name, hash_password(password))
    except Exception as exc:
        if "unique" in str(exc).lower():
            raise EmailAlreadyRegistered("An account with this email already exists") from exc
        raise


def authenticate_user(email: str, password: str) -> dict:
    user = get_user_by_email(email.strip().lower())
    dummy = "pbkdf2_sha256$390000$MDEyMzQ1Njc4OWFiY2RlZg==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    encoded = user["password_hash"] if user else dummy
    valid = verify_password(password, encoded)
    if not user or not valid or user["is_active"] is not True:
        raise InvalidCredentials("Email or password is incorrect")
    return user


def validate_auth_config() -> None:
    """Fail during startup when a non-local deployment has no session secret."""
    _secret()
