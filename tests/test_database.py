import sqlite3

import pytest

from backend.database import (
    add_document,
    complete_document,
    create_thread,
    delete_document_record,
    delete_thread_record,
    get_document_by_hash,
    list_documents,
    list_threads,
    reserve_document,
    thread_belongs_to_owner,
)


def test_thread_ownership_is_enforced_and_scoped(tmp_path):
    db = tmp_path / "test.db"
    assert create_thread("user-a", "chat_1", db)
    assert not create_thread("user-b", "chat_1", db)
    assert thread_belongs_to_owner("user-a", "chat_1", db)
    assert not thread_belongs_to_owner("user-b", "chat_1", db)
    assert list_threads("user-a", db) == ["chat_1"]
    assert list_threads("user-b", db) == []


def test_documents_are_persisted_deduplicated_and_deleted(tmp_path):
    db = tmp_path / "test.db"
    create_thread("user-a", "chat_1", db)
    payload = dict(
        owner_id="user-a", thread_id="chat_1", filename="paper.pdf",
        filepath="uploads/a.pdf", content_sha256="a" * 64,
        file_size=100, pages=2, chunks=3, parent_ids=["parent-1"], db_path=db,
    )
    assert add_document(**payload)
    assert not add_document(**payload)
    saved = get_document_by_hash("user-a", "chat_1", "a" * 64, db)
    assert saved["filename"] == "paper.pdf"
    assert list_documents("user-a", "chat_1", db)[0]["pages"] == 2
    assert delete_document_record("user-a", "chat_1", "a" * 64, db)
    assert get_document_by_hash("user-a", "chat_1", "a" * 64, db) is None


def test_documents_cannot_be_added_to_another_users_thread(tmp_path):
    db = tmp_path / "test.db"
    create_thread("user-a", "chat_1", db)
    with pytest.raises(PermissionError):
        add_document(
            owner_id="user-b", thread_id="chat_1", filename="paper.pdf",
            filepath="uploads/a.pdf", content_sha256="b" * 64,
            file_size=100, pages=2, chunks=3, parent_ids=[], db_path=db,
        )


def test_migrates_existing_documents_table_without_losing_rows(tmp_path, monkeypatch):
    # This migration test verifies that production does not guess ownership
    # for legacy rows that have no authenticated user relationship.
    monkeypatch.delenv("APP_ENV", raising=False)
    db = tmp_path / "legacy.db"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE documents (id INTEGER PRIMARY KEY, thread_id TEXT, filename TEXT, filepath TEXT, upload_time TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO documents(thread_id, filename, filepath) VALUES ('chat_old', 'old.pdf', 'uploaded_pdfs/chat_old/old.pdf')"
        )
    assert list_documents("local-dev-user", "chat_old", db) == []
    with sqlite3.connect(db) as migrated:
        row = migrated.execute("SELECT filename, owner_id FROM documents").fetchone()
    assert row == ("old.pdf", None)


def test_delete_thread_only_deletes_matching_owner(tmp_path):
    db = tmp_path / "test.db"
    create_thread("user-a", "chat_1", db)
    assert not delete_thread_record("user-b", "chat_1", db)
    assert thread_belongs_to_owner("user-a", "chat_1", db)
    assert delete_thread_record("user-a", "chat_1", db)
    assert not thread_belongs_to_owner("user-a", "chat_1", db)
    assert list_documents("user-a", "chat_1", db) == []


def test_document_reservation_prevents_duplicate_ingestion(tmp_path):
    db = tmp_path / "reservations.db"
    create_thread("user-a", "chat_1", db)
    payload = dict(
        owner_id="user-a", thread_id="chat_1", filename="paper.pdf",
        filepath="uploads/paper.pdf", content_sha256="c" * 64, file_size=100, db_path=db,
    )
    assert reserve_document(**payload)
    assert not reserve_document(**payload)
    assert list_documents("user-a", "chat_1", db) == []
    assert complete_document(
        owner_id="user-a", thread_id="chat_1", content_sha256="c" * 64,
        pages=1, chunks=1, parent_ids=["parent-1"], db_path=db,
    )
    assert len(list_documents("user-a", "chat_1", db)) == 1


def test_development_migration_assigns_legacy_uploads_to_local_owner(tmp_path, monkeypatch):
    db = tmp_path / "legacy-dev.db"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE documents (id INTEGER PRIMARY KEY, thread_id TEXT, filename TEXT, filepath TEXT, upload_time TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO documents(thread_id, filename, filepath) VALUES ('chat_local', 'old.pdf', 'uploaded_pdfs/chat_local/old.pdf')"
        )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DEV_USER_ID", "harish-local")
    assert create_thread("dev:harish-local", "chat_local", db)
    assert thread_belongs_to_owner("dev:harish-local", "chat_local", db)
    with sqlite3.connect(db) as migrated:
        row = migrated.execute("SELECT owner_id FROM documents").fetchone()
    assert row == ("dev:harish-local",)


def test_stale_processing_reservation_can_be_reclaimed_after_crash(tmp_path):
    db = tmp_path / "stale.db"
    create_thread("user-a", "chat_1", db)
    payload = dict(
        owner_id="user-a", thread_id="chat_1", filename="paper.pdf",
        filepath="uploads/paper.pdf", content_sha256="d" * 64, file_size=100, db_path=db,
    )
    assert reserve_document(**payload)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "UPDATE documents SET upload_time=datetime('now', '-2 hours') "
            "WHERE content_sha256=?",
            ("d" * 64,),
        )
    assert reserve_document(**payload)
    assert not reserve_document(**payload)


def test_thread_metadata_updates_without_loading_conversation_graph(tmp_path):
    from backend.database import list_thread_metadata, record_thread_message

    db = tmp_path / "thread-metadata.db"
    assert create_thread("user-a", "chat_metadata", db)
    before = list_thread_metadata("user-a", db)
    assert before[0]["thread_id"] == "chat_metadata"
    assert before[0]["title"] is None
    assert before[0]["message_count"] == 0

    assert record_thread_message(
        "user-a", "chat_metadata", "  Compare recent   research on asthma  ", db
    )
    after = list_thread_metadata("user-a", db)
    assert after[0]["title"] == "Compare recent research on asthma"
    assert after[0]["message_count"] == 2
    assert after[0]["updated_at"] is not None

    assert record_thread_message("user-a", "chat_metadata", "A follow-up question", db)
    updated = list_thread_metadata("user-a", db)
    assert updated[0]["title"] == "Compare recent research on asthma"
    assert updated[0]["message_count"] == 4
    assert not record_thread_message("user-b", "chat_metadata", "Private", db)
