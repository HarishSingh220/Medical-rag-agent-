import pytest

from backend.auth import AuthenticationRequired, resolve_owner_id


def test_development_identity_is_stable_and_namespaced():
    assert resolve_owner_id(app_env="development") == "dev:local-dev-user"
    assert resolve_owner_id(app_env="development", dev_user_id="alice") == "dev:alice"


def test_production_requires_authenticated_oidc_claims():
    with pytest.raises(AuthenticationRequired):
        resolve_owner_id({}, app_env="production")


def test_production_identity_uses_issuer_and_subject_not_email():
    claims = {
        "is_logged_in": True,
        "iss": "https://accounts.example.com",
        "sub": "12345",
        "email": "person@example.com",
    }
    owner = resolve_owner_id(claims, app_env="production")
    assert owner.startswith("oidc:")
    assert owner == resolve_owner_id({**claims, "email": "changed@example.com"}, app_env="production")
    assert owner != resolve_owner_id({**claims, "iss": "https://other.example.com"}, app_env="production")


def test_production_rejects_missing_subject_or_issuer():
    with pytest.raises(AuthenticationRequired):
        resolve_owner_id({"is_logged_in": True, "iss": "https://idp"}, app_env="production")
    with pytest.raises(AuthenticationRequired):
        resolve_owner_id({"is_logged_in": True, "sub": "user"}, app_env="production")


def test_test_environment_does_not_bypass_production_authentication():
    with pytest.raises(AuthenticationRequired):
        resolve_owner_id(app_env="test")
