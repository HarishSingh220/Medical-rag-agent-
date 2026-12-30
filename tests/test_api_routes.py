import os

# These tests intentionally exercise the local-only cookie defaults.
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("FRONTEND_ORIGINS", "http://localhost:5173")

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

        # Listing conversations must use SQLite metadata, not load the LLM/RAG graph.
        listed = first_client.get("/api/threads")
        assert listed.status_code == 200
        assert listed.json()["threads"][0]["id"] == thread_id

        with TestClient(app) as second_client:
            second = _register(second_client, "second@example.com")
            assert second.status_code == 201
            response = second_client.get(f"/api/threads/{thread_id}/messages")
            assert response.status_code == 404


def test_health_is_available_without_initialising_the_language_model(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "health.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_upload_request_rejects_too_many_files_before_indexing(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "upload-limit.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        assert _register(client, "upload@example.com").status_code == 201
        created = client.post("/api/threads", headers=ORIGIN)
        thread_id = created.json()["thread"]["id"]
        files = [
            ("files", (f"paper-{index}.pdf", b"%PDF-1.4 test", "application/pdf"))
            for index in range(6)
        ]
        response = client.post(
            f"/api/threads/{thread_id}/documents",
            headers=ORIGIN,
            files=files,
        )
        assert response.status_code == 413


def test_upload_endpoint_enforces_maximum_file_count(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_DB_PATH", str(tmp_path / "upload-count.db"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-key-with-at-least-32-characters")

    with TestClient(app) as client:
        assert _register(client, "uploads@example.com").status_code == 201
        created = client.post("/api/threads", headers=ORIGIN)
        thread_id = created.json()["thread"]["id"]
        files = [
            ("files", (f"paper-{index}.pdf", b"%PDF-1.4 test", "application/pdf"))
            for index in range(6)
        ]
        response = client.post(
            f"/api/threads/{thread_id}/documents",
            headers=ORIGIN,
            files=files,
        )
        assert response.status_code == 413
