import pytest

from backend.api_auth import (
    EmailAlreadyRegistered,
    InvalidCredentials,
    authenticate_user,
    hash_password,
    issue_session,
    register_user,
    revoke_session,
    verify_password,
    verify_session_token,
)


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("secure-password-123")
    second = hash_password("secure-password-123")
    assert first != second
    assert verify_password("secure-password-123", first)
    assert not verify_password("wrong-password-123", first)


def test_registration_login_and_session_revocation(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-auth-secret-that-is-at-least-32-bytes-long")
    monkeypatch.setenv("APP_ENV", "test")

    user = register_user("researcher@example.com", "secure-password-123", "Researcher")
    assert user["email"] == "researcher@example.com"
    assert authenticate_user("RESEARCHER@example.com", "secure-password-123")["user_id"] == user["user_id"]

    token, session_id, expires = issue_session(user)
    principal = verify_session_token(token)
    assert principal["owner_id"] == f"user:{user['user_id']}"
    assert principal["session_id"] == session_id
    assert expires > 0

    revoke_session(session_id)
    with pytest.raises(InvalidCredentials):
        verify_session_token(token)


def test_registration_rejects_weak_password_and_duplicate_email(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "auth.db"))
    with pytest.raises(ValueError):
        register_user("researcher@example.com", "short", "Researcher")

    register_user("researcher@example.com", "secure-password-123", "Researcher")
    with pytest.raises(EmailAlreadyRegistered):
        register_user("RESEARCHER@example.com", "secure-password-123", "Another")
