"""Build the built-in medical corpus from trusted local reference PDFs."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

import fitz
from langchain_core.documents import Document

from backend.retrieval import build_medical_parent_retriever, parent_splitter
from backend.vector_store import medical_store

logger = logging.getLogger(__name__)
GUIDELINE_CATALOG_PATH = Path(os.getenv("GUIDELINE_CATALOG_PATH", "guidelines/catalog.json"))


def _guideline_metadata(filename: str) -> dict:
    if not GUIDELINE_CATALOG_PATH.is_file():
        return {}
    try:
        entries = json.loads(GUIDELINE_CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read curated guideline catalogue")
        return {}
    for item in entries if isinstance(entries, list) else []:
        if Path(str(item.get("filename", ""))).stem.casefold() == Path(filename).stem.casefold():
            return {
                "category": "medical_guideline",
                "source_type": "clinical_guideline",
                "source_title": item.get("title") or filename,
                "publisher": item.get("publisher", ""),
                "year": item.get("year"),
                "url": item.get("url", ""),
                "guideline_id": item.get("id", ""),
            }
    return {}


def _parent_id(document: Document) -> str:
    raw = "|".join((
        document.metadata.get("filename", ""),
        str(document.metadata.get("page", "")),
        document.page_content,
    ))
    return "med_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _write_jsonl(documents: list[Document], output_path: str | Path) -> None:
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as output:
        for document in documents:
            output.write(json.dumps({
                "page_content": document.page_content,
                "metadata": document.metadata,
            }, ensure_ascii=False) + "\n")
    temporary.replace(destination)


def _ingest_parents(retriever, parents: list[Document]) -> None:
    batch_size = 4000
    try:
        batch_size = retriever.vectorstore._collection._client.get_max_batch_size()
    except Exception:
        logger.debug("Using conservative Chroma batch size fallback")
    parent_buffer, child_buffer, child_ids = [], [], []

    def flush():
        if child_buffer:
            retriever.vectorstore.add_documents(child_buffer, ids=child_ids)
            retriever.docstore.mset(parent_buffer)
            parent_buffer.clear()
            child_buffer.clear()
            child_ids.clear()

    for parent in parents:
        parent_id = _parent_id(parent)
        parent.metadata[retriever.id_key] = parent_id
        for index, child in enumerate(retriever.child_splitter.split_documents([parent])):
            child.metadata.update(parent.metadata)
            child.metadata[retriever.id_key] = parent_id
            child_buffer.append(child)
            child_ids.append(f"{parent_id}_child_{index}")
        parent_buffer.append((parent_id, parent))
        if len(child_buffer) >= max(1, batch_size - 50):
            flush()
    flush()


def ingest_medical_directory(
    folder_path: str | Path = "medical_data",
    corpus_out: str | Path | None = None,
    *,
    reset_store: bool = True,
) -> dict[str, int]:
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Medical source directory not found: {folder}")

    raw_pages = []
    for pdf_path in sorted(folder.glob("*.pdf")):
        try:
            with fitz.open(pdf_path) as pdf:
                if pdf.is_encrypted:
                    logger.warning("Skipping password-protected reference PDF: %s", pdf_path.name)
                    continue
                for page_number, page in enumerate(pdf, 1):
                    text = page.get_text().strip()
                    if text:
                        raw_pages.append(Document(
                            page_content=text,
                            metadata={
                                "filename": pdf_path.name,
                                "page": page_number,
                                "category": "medical_reference",
                                "source_title": pdf_path.name,
                                "source_type": "medical_reference",
                                **_guideline_metadata(pdf_path.name),
                            },
                        ))
        except Exception:
            logger.exception("Failed parsing reference PDF %s", pdf_path.name)

    if not raw_pages:
        raise ValueError(f"No readable text found in PDF files under {folder}")

    parents = parent_splitter.split_documents(raw_pages)
    retriever = build_medical_parent_retriever()
    if reset_store:
        # Remove old SQL parent records as well as Chroma child vectors.
        old = medical_store.get(include=["metadatas"])
        old_ids = {
            metadata[retriever.id_key]
            for metadata in (old.get("metadatas") or [])
            if metadata and metadata.get(retriever.id_key)
        }
        if old_ids:
            retriever.docstore.mdelete(list(old_ids))
        old_vector_ids = old.get("ids") or []
        if old_vector_ids:
            medical_store.delete(ids=old_vector_ids)

    _ingest_parents(retriever, parents)
    _write_jsonl(parents, corpus_out or os.getenv("MEDICAL_CHUNKS_PATH", "medical_chunks.jsonl"))
    summary = {"pages": len(raw_pages), "chunks": len(parents)}
    logger.info("Built medical corpus: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ingest_medical_directory()
