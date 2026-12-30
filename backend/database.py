"""SQLite persistence for chat ownership and uploaded-document metadata."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY: set[str] = set()


def _database_path(db_path: str | Path | None = None) -> str:
    return str(db_path or os.getenv("MEDICAL_DB_PATH", "medical.db"))


@contextmanager
def _connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    path = _database_path(db_path)
    if path != ":memory:":
        Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        key = str(Path(path).expanduser().resolve()) if path != ":memory:" else path
        if key not in _SCHEMA_READY:
            with _SCHEMA_LOCK:
                if key not in _SCHEMA_READY:
                    _ensure_schema(connection)
                    connection.commit()
                    _SCHEMA_READY.add(key)
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS threads (
            thread_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            title TEXT,
            message_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id TEXT NOT NULL,
            owner_id TEXT,
            filename TEXT NOT NULL,
            filepath TEXT NOT NULL,
            content_sha256 TEXT,
            file_size INTEGER,
            pages INTEGER,
            chunks INTEGER,
            parent_ids_json TEXT,
            status TEXT NOT NULL DEFAULT 'ready',
            upload_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS auth_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
    """)
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id, expires_at)"
    )

    thread_columns = {row[1] for row in connection.execute("PRAGMA table_info(threads)")}
    thread_migrations = {
        "title": "TEXT",
        "message_count": "INTEGER NOT NULL DEFAULT 0",
        "updated_at": "TIMESTAMP",
    }
    for name, definition in thread_migrations.items():
        if name not in thread_columns:
            connection.execute(f"ALTER TABLE threads ADD COLUMN {name} {definition}")
    connection.execute(
        "UPDATE threads SET updated_at=COALESCE(updated_at, created_at, CURRENT_TIMESTAMP)"
    )

    columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    migrations = {
        "owner_id": "TEXT",
        "content_sha256": "TEXT",
        "file_size": "INTEGER",
        "pages": "INTEGER",
        "chunks": "INTEGER",
        "parent_ids_json": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'ready'",
    }
    for name, definition in migrations.items():
        if name not in columns:
            connection.execute(f"ALTER TABLE documents ADD COLUMN {name} {definition}")

    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_threads_owner_created ON threads(owner_id, updated_at DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_owner_thread ON documents(owner_id, thread_id)"
    )
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_thread_hash "
        "ON documents(thread_id, content_sha256) WHERE content_sha256 IS NOT NULL"
    )

    # Only a local development database may assign existing records to the
    # configured developer. Production leaves legacy rows unowned by default.
    if os.getenv("APP_ENV", "production").lower() in {"development", "dev", "local"}:
        owner = f"dev:{os.getenv('DEV_USER_ID', 'local-dev-user')}"
        connection.execute("UPDATE documents SET owner_id=? WHERE owner_id IS NULL", (owner,))
        connection.execute(
            "INSERT OR IGNORE INTO threads(thread_id, owner_id) "
            "SELECT DISTINCT thread_id, ? FROM documents WHERE thread_id IS NOT NULL",
            (owner,),
        )


def init_database(db_path: str | Path | None = None) -> None:
    with _connection(db_path):
        pass


def create_thread(owner_id: str, thread_id: str, db_path: str | Path | None = None) -> bool:
    if not owner_id or not thread_id:
        raise ValueError("owner_id and thread_id are required")
    with _connection(db_path) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO threads(thread_id, owner_id) VALUES (?, ?)",
            (thread_id, owner_id),
        )
        row = connection.execute(
            "SELECT owner_id FROM threads WHERE thread_id=?", (thread_id,)
        ).fetchone()
        return bool(row and row["owner_id"] == owner_id)


def thread_belongs_to_owner(owner_id: str, thread_id: str, db_path=None) -> bool:
    with _connection(db_path) as connection:
        return connection.execute(
            "SELECT 1 FROM threads WHERE thread_id=? AND owner_id=?",
            (thread_id, owner_id),
        ).fetchone() is not None


def list_threads(owner_id: str, db_path=None) -> list[str]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            "SELECT thread_id FROM threads WHERE owner_id=? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
        return [row["thread_id"] for row in rows]


def reserve_document(*, owner_id: str, thread_id: str, filename: str, filepath: str,
                     content_sha256: str, file_size: int, db_path=None) -> bool:
    """Atomically reserve a content hash before expensive vector ingestion."""
    with _connection(db_path) as connection:
        if not connection.execute(
            "SELECT 1 FROM threads WHERE thread_id=? AND owner_id=?",
            (thread_id, owner_id),
        ).fetchone():
            raise PermissionError("Thread does not belong to the current user")
        cursor = connection.execute(
            """INSERT OR IGNORE INTO documents(
                owner_id, thread_id, filename, filepath, content_sha256, file_size, status
            ) VALUES (?, ?, ?, ?, ?, ?, 'processing')""",
            (owner_id, thread_id, filename, filepath, content_sha256, file_size),
        )
        if cursor.rowcount == 1:
            return True

        # Recover reservations left behind by a process crash. The conditional
        # update is atomic, so only one retry worker can claim a stale upload.
        recovered = connection.execute(
            """UPDATE documents
               SET filename=?, filepath=?, file_size=?, upload_time=CURRENT_TIMESTAMP
               WHERE owner_id=? AND thread_id=? AND content_sha256=?
                 AND status='processing'
                 AND upload_time < datetime('now', '-1 hour')""",
            (filename, filepath, file_size, owner_id, thread_id, content_sha256),
        )
        return recovered.rowcount == 1


def complete_document(*, owner_id: str, thread_id: str, content_sha256: str,
                      pages: int, chunks: int, parent_ids: list[str], db_path=None) -> bool:
    with _connection(db_path) as connection:
        cursor = connection.execute(
            """UPDATE documents SET pages=?, chunks=?, parent_ids_json=?, status='ready'
               WHERE owner_id=? AND thread_id=? AND content_sha256=? AND status='processing'""",
            (pages, chunks, json.dumps(parent_ids), owner_id, thread_id, content_sha256),
        )
        return cursor.rowcount == 1


def add_document(*, owner_id: str, thread_id: str, filename: str, filepath: str,
                 content_sha256: str, file_size: int, pages: int, chunks: int,
                 parent_ids: list[str], db_path=None) -> bool:
    """Convenience wrapper for non-concurrent imports and tests."""
    if not reserve_document(
        owner_id=owner_id, thread_id=thread_id, filename=filename, filepath=filepath,
        content_sha256=content_sha256, file_size=file_size, db_path=db_path,
    ):
        return False
    if not complete_document(
        owner_id=owner_id, thread_id=thread_id, content_sha256=content_sha256,
        pages=pages, chunks=chunks, parent_ids=parent_ids, db_path=db_path,
    ):
        raise RuntimeError("Document reservation could not be completed")
    return True


def get_document_by_hash(owner_id: str, thread_id: str, content_sha256: str, db_path=None):
    with _connection(db_path) as connection:
        row = connection.execute(
            """SELECT * FROM documents
               WHERE owner_id=? AND thread_id=? AND content_sha256=?""",
            (owner_id, thread_id, content_sha256),
        ).fetchone()
        return dict(row) if row else None


def list_documents(owner_id: str, thread_id: str, db_path=None, *,
                   include_processing: bool = False) -> list[dict[str, Any]]:
    status_clause = "" if include_processing else " AND status='ready'"
    with _connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM documents WHERE owner_id=? AND thread_id=?" +
            status_clause + " ORDER BY upload_time",
            (owner_id, thread_id),
        ).fetchall()
        return [dict(row) for row in rows]


def delete_document_record(owner_id: str, thread_id: str, content_sha256: str, db_path=None) -> bool:
    with _connection(db_path) as connection:
        cursor = connection.execute(
            "DELETE FROM documents WHERE owner_id=? AND thread_id=? AND content_sha256=?",
            (owner_id, thread_id, content_sha256),
        )
        return cursor.rowcount > 0


def delete_thread_record(owner_id: str, thread_id: str, db_path=None) -> bool:
    with _connection(db_path) as connection:
        connection.execute(
            "DELETE FROM documents WHERE owner_id=? AND thread_id=?", (owner_id, thread_id)
        )
        cursor = connection.execute(
            "DELETE FROM threads WHERE thread_id=? AND owner_id=?", (thread_id, owner_id)
        )
        return cursor.rowcount > 0



def create_user(email: str, full_name: str, password_hash: str, db_path=None) -> dict:
    import uuid
    user_id = uuid.uuid4().hex
    with _connection(db_path) as connection:
        connection.execute(
            "INSERT INTO users(user_id, email, full_name, password_hash) VALUES (?, ?, ?, ?)",
            (user_id, email.strip().lower(), full_name.strip(), password_hash),
        )
    return get_user(user_id, db_path)


def get_user_by_email(email: str, db_path=None) -> dict | None:
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT user_id, email, full_name, password_hash, is_active "
            "FROM users WHERE email=? COLLATE NOCASE",
            (email.strip().lower(),),
        ).fetchone()
        if not row:
            return None
        user = dict(row)
        user["is_active"] = bool(user["is_active"])
        return user


def get_user(user_id: str, db_path=None) -> dict | None:
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT user_id, email, full_name, is_active, created_at "
            "FROM users WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if not row:
            return None
        user = dict(row)
        user["is_active"] = bool(user["is_active"])
        return user


def create_auth_session(session_id: str, user_id: str, expires_at: int, db_path=None) -> None:
    with _connection(db_path) as connection:
        connection.execute(
            "INSERT INTO auth_sessions(session_id, user_id, expires_at) VALUES (?, ?, ?)",
            (session_id, user_id, expires_at),
        )


def get_auth_session(session_id: str, db_path=None) -> dict | None:
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT session_id, user_id, expires_at, revoked "
            "FROM auth_sessions WHERE session_id=?",
            (session_id,),
        ).fetchone()
        if not row:
            return None
        session = dict(row)
        session["revoked"] = bool(session["revoked"])
        session["expires_at"] = int(session["expires_at"])
        return session


def revoke_auth_session(session_id: str, db_path=None) -> None:
    with _connection(db_path) as connection:
        connection.execute(
            "UPDATE auth_sessions SET revoked=1 WHERE session_id=?",
            (session_id,),
        )



def list_thread_metadata(owner_id: str, db_path=None) -> list[dict[str, Any]]:
    """Return conversation-list metadata without loading LangGraph or ML models."""
    with _connection(db_path) as connection:
        rows = connection.execute(
            """SELECT thread_id, title, message_count, created_at, updated_at
               FROM threads WHERE owner_id=? ORDER BY updated_at DESC, created_at DESC""",
            (owner_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def record_thread_message(owner_id: str, thread_id: str, first_question: str, db_path=None) -> bool:
    """Update title/activity metadata after a completed chat turn."""
    clean_title = " ".join(first_question.split())[:64] or "Research conversation"
    with _connection(db_path) as connection:
        cursor = connection.execute(
            """UPDATE threads
               SET title=CASE WHEN title IS NULL OR title='' THEN ? ELSE title END,
                   message_count=message_count+2,
                   updated_at=CURRENT_TIMESTAMP
               WHERE thread_id=? AND owner_id=?""",
            (clean_title, thread_id, owner_id),
        )
        return cursor.rowcount == 1
