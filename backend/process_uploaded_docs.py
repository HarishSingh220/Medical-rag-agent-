"""Validated PDF ingestion and complete cleanup of thread-scoped documents."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
from pathlib import Path

import fitz
from langchain_core.documents import Document

from backend.database import (
    complete_document,
    delete_document_record,
    get_document_by_hash,
    list_documents,
    reserve_document,
    thread_belongs_to_owner,
)
from backend.document_security import validate_pdf_upload
from backend.retrieval import get_uploaded_parent_retriever, parent_splitter

logger = logging.getLogger(__name__)
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "500"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", "uploaded_pdfs")).expanduser().resolve()
THREAD_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _safe_upload_path(owner_id: str, thread_id: str, document_id: str) -> Path:
    if not THREAD_ID_PATTERN.fullmatch(thread_id):
        raise ValueError("Invalid conversation identifier")
    owner_folder = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:20]
    thread_dir = (UPLOAD_ROOT / owner_folder / thread_id).resolve()
    if not thread_dir.is_relative_to(UPLOAD_ROOT):
        raise ValueError("Invalid upload destination")
    thread_dir.mkdir(parents=True, exist_ok=True)
    return thread_dir / f"{document_id}.pdf"


def _extract_pdf(content: bytes, filename: str, thread_id: str, owner_id: str, document_id: str):
    try:
        pdf = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise ValueError("The uploaded file could not be parsed as a PDF") from exc
    with pdf:
        if pdf.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported")
        page_count = len(pdf)
        if page_count == 0:
            raise ValueError("The PDF contains no pages")
        if page_count > MAX_PDF_PAGES:
            raise ValueError(f"The PDF exceeds the {MAX_PDF_PAGES}-page limit")

        documents = []
        for page_number, page in enumerate(pdf, start=1):
            text = page.get_text().strip()
            if text:
                documents.append(Document(
                    page_content=text,
                    metadata={
                        "thread_id": thread_id,
                        "owner_id": owner_id,
                        "document_id": document_id,
                        "filename": filename,
                        "page": page_number,
                        "category": "user_upload",
                    },
                ))
    if not documents:
        raise ValueError(
            "No selectable text was found. Scanned/image-only PDFs require OCR, which is not enabled yet."
        )
    return documents, page_count


def _remove_index(thread_id: str, owner_id: str, document_id: str,
                  parent_ids: list[str] | None = None) -> None:
    """Attempt both parent and vector deletion; keep metadata if either fails."""
    filters = {"$and": [
        {"thread_id": thread_id}, {"owner_id": owner_id}, {"document_id": document_id}
    ]}
    retriever = get_uploaded_parent_retriever(thread_id, owner_id)
    known_parent_ids = set(parent_ids or [])
    errors = []
    try:
        result = retriever.vectorstore.get(where=filters, include=["metadatas"])
        known_parent_ids.update(
            metadata["doc_id"] for metadata in (result.get("metadatas") or [])
            if metadata and metadata.get("doc_id")
        )
    except Exception as exc:
        logger.exception("Could not enumerate vector metadata during document cleanup")
        errors.append(exc)

    if known_parent_ids:
        try:
            retriever.docstore.mdelete(list(known_parent_ids))
        except Exception as exc:
            logger.exception("Could not remove parent documents for %s", document_id)
            errors.append(exc)

    try:
        retriever.vectorstore.delete(where=filters)
    except Exception as exc:
        logger.exception("Could not remove child vectors for %s", document_id)
        errors.append(exc)
    if errors:
        raise RuntimeError(f"Index cleanup for document {document_id} was incomplete") from errors[0]


def ingest_parent_documents(retriever, parent_docs: list[Document]) -> list[str]:
    """Batch child vectors while retaining parent documents in SQLStore."""
    batch_size = 4000
    try:
        batch_size = retriever.vectorstore._collection._client.get_max_batch_size()
    except Exception:
        logger.debug("Using conservative Chroma batch size fallback")

    parent_buffer, child_buffer, child_ids = [], [], []
    parent_ids = []

    def flush():
        if child_buffer:
            retriever.vectorstore.add_documents(child_buffer, ids=child_ids)
            retriever.docstore.mset(parent_buffer)
            parent_buffer.clear()
            child_buffer.clear()
            child_ids.clear()

    for parent in parent_docs:
        metadata = parent.metadata
        raw = "|".join((
            metadata.get("owner_id", ""),
            metadata.get("thread_id", ""),
            metadata.get("document_id", ""),
            metadata.get("filename", ""),
            parent.page_content,
        ))
        parent_id = "up_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()
        parent.metadata[retriever.id_key] = parent_id
        parent_ids.append(parent_id)
        for child_number, child in enumerate(retriever.child_splitter.split_documents([parent])):
            child.metadata.update(parent.metadata)
            child.metadata[retriever.id_key] = parent_id
            child_buffer.append(child)
            child_ids.append(f"{parent_id}_child_{child_number}")
        parent_buffer.append((parent_id, parent))
        if len(child_buffer) >= max(1, batch_size - 50):
            flush()
    flush()
    return parent_ids


def process_uploaded_files(owner_id: str, thread_id: str, uploaded_files) -> dict:
    """Index validated PDFs and persist their metadata only after ingestion succeeds."""
    if not owner_id or not thread_belongs_to_owner(owner_id, thread_id):
        raise PermissionError("Thread does not belong to the current user")

    retriever = get_uploaded_parent_retriever(thread_id, owner_id)
    results = {}
    for uploaded_file in uploaded_files:
        size_hint = getattr(uploaded_file, "size", None)
        if isinstance(size_hint, int) and size_hint > MAX_UPLOAD_BYTES:
            raise ValueError(f"{uploaded_file.name} exceeds the upload size limit")
        content = uploaded_file.getvalue()
        filename, document_id = validate_pdf_upload(
            uploaded_file.name, content,
            content_type=getattr(uploaded_file, "type", None),
            max_bytes=MAX_UPLOAD_BYTES,
        )
        saved_path = _safe_upload_path(owner_id, thread_id, document_id)
        if not reserve_document(
            owner_id=owner_id, thread_id=thread_id, filename=filename,
            filepath=str(saved_path), content_sha256=document_id, file_size=len(content),
        ):
            results[filename] = {"duplicate": True}
            continue

        parent_ids = []
        try:
            page_docs, page_count = _extract_pdf(content, filename, thread_id, owner_id, document_id)
            parents = parent_splitter.split_documents(page_docs)
            saved_path.write_bytes(content)
            parent_ids = ingest_parent_documents(retriever, parents)
            if not complete_document(
                owner_id=owner_id, thread_id=thread_id, content_sha256=document_id,
                pages=page_count, chunks=len(parents), parent_ids=parent_ids,
            ):
                raise RuntimeError("Document indexing completed but its reservation was lost")
        except Exception:
            logger.exception("Failed to ingest PDF %s", filename)
            try:
                _remove_index(thread_id, owner_id, document_id, parent_ids)
            except Exception:
                # Keep the processing row and source file so cleanup can be retried.
                logger.exception("Partial-index cleanup failed; retaining recovery metadata")
            else:
                saved_path.unlink(missing_ok=True)
                delete_document_record(owner_id, thread_id, document_id)
            raise

        results[filename] = {
            "pages": page_count, "chunks": len(parents), "document_id": document_id
        }
    return results


def delete_uploaded_document(owner_id: str, thread_id: str, document_id: str) -> bool:
    record = get_document_by_hash(owner_id, thread_id, document_id)
    if not record:
        return False
    try:
        parent_ids = json.loads(record.get("parent_ids_json") or "[]")
    except (TypeError, ValueError):
        parent_ids = []
    _remove_index(thread_id, owner_id, document_id, parent_ids)
    filepath = Path(record["filepath"]).expanduser().resolve()
    if filepath.is_relative_to(UPLOAD_ROOT):
        filepath.unlink(missing_ok=True)
    delete_document_record(owner_id, thread_id, document_id)
    return True


def delete_thread_uploaded_data(owner_id: str, thread_id: str) -> None:
    """Remove user files, child vectors and parent documents for one owned thread."""
    if not thread_belongs_to_owner(owner_id, thread_id):
        raise PermissionError("Thread does not belong to the current user")

    records = list_documents(owner_id, thread_id, include_processing=True)
    for record in records:
        document_id = record.get("content_sha256")
        if document_id:
            delete_uploaded_document(owner_id, thread_id, document_id)
        else:
            # Legacy files have no hash metadata; their path is checked before unlinking.
            filepath = Path(record["filepath"]).expanduser().resolve()
            if filepath.is_relative_to(UPLOAD_ROOT):
                filepath.unlink(missing_ok=True)

    retriever = get_uploaded_parent_retriever(thread_id, owner_id)
    # Also clear thread-scoped vectors created by older versions without owner/hash metadata.
    result = retriever.vectorstore.get(where={"thread_id": thread_id}, include=["metadatas"])
    parent_ids = {
        metadata["doc_id"] for metadata in (result.get("metadatas") or [])
        if metadata and metadata.get("doc_id")
    }
    if parent_ids:
        retriever.docstore.mdelete(list(parent_ids))
    retriever.vectorstore.delete(where={"thread_id": thread_id})

    owner_folder = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:20]
    thread_dir = (UPLOAD_ROOT / owner_folder / thread_id).resolve()
    if thread_dir.is_relative_to(UPLOAD_ROOT) and thread_dir.exists():
        shutil.rmtree(thread_dir)
    # Legacy storage used uploaded_pdfs/<thread_id>.
    legacy_dir = (UPLOAD_ROOT / thread_id).resolve()
    if legacy_dir.is_relative_to(UPLOAD_ROOT) and legacy_dir.exists():
        shutil.rmtree(legacy_dir)
