from fastapi.testclient import TestClient

from backend.api import app


ORIGIN = {"Origin": "http://localhost:5173"}


def _register(client: TestClient, email: str):
    return client.post(
        "/api/auth/register",
        headers=ORIGIN,
        json={
            "email": email,
            "password": "secure-password-123",
            "full_name": "Researcher",
        },
    )


def test_register_me_login_and_logout_http_only_cookie(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        registered = _register(client, "researcher@example.com")
        assert registered.status_code == 201
        cookie = registered.headers.get("set-cookie", "")
        assert "medassist_session=" in cookie
        assert "httponly" in cookie.lower()
        assert registered.json()["user"]["email"] == "researcher@example.com"

        current = client.get("/api/auth/me")
        assert current.status_code == 200
        assert current.json()["user"]["fullName"] == "Researcher"

        logout = client.post("/api/auth/logout", headers=ORIGIN)
        assert logout.status_code == 200
        assert logout.json()["ok"] is True
        assert client.get("/api/auth/me").status_code == 401

        login = client.post(
            "/api/auth/login",
            headers=ORIGIN,
            json={"email": "RESEARCHER@example.com", "password": "secure-password-123"},
        )
        assert login.status_code == 200
        assert client.get("/api/auth/me").status_code == 200

        bad_login = client.post(
            "/api/auth/login",
            headers=ORIGIN,
            json={"email": "researcher@example.com", "password": "incorrect-password"},
        )
        assert bad_login.status_code == 401


def test_registration_rejects_duplicate_email(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "duplicate.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        assert _register(client, "researcher@example.com").status_code == 201
        duplicate = _register(client, "RESEARCHER@example.com")
        assert duplicate.status_code == 409


def test_mutating_requests_reject_untrusted_origin(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "origin.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        response = client.post(
            "/api/auth/register",
            headers={"Origin": "https://malicious.example"},
            json={
                "email": "researcher@example.com",
                "password": "secure-password-123",
                "full_name": "Researcher",
            },
        )
        assert response.status_code == 403


def test_conversation_cannot_be_opened_by_another_user(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "ownership.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as first_client:
        first = _register(first_client, "first@example.com")
        assert first.status_code == 201
        created = first_client.post("/api/threads", headers=ORIGIN)
        assert created.status_code == 201
        thread_id = created.json()["thread"]["id"]

        with TestClient(app) as second_client:
            second = _register(second_client, "second@example.com")
            assert second.status_code == 201
            response = second_client.get(f"/api/threads/{thread_id}/messages")
            assert response.status_code == 404
