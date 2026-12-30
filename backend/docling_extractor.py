"""Docling-first PDF text extraction with an explicit PyMuPDF fallback."""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from langchain_core.documents import Document

logger = logging.getLogger(__name__)


def extract_pdf_pages(content: bytes, filename: str, metadata: dict) -> tuple[list[Document], int]:
    import fitz

    with fitz.open(stream=content, filetype="pdf") as pdf:
        if pdf.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported")
        page_count = len(pdf)
        if page_count == 0:
            raise ValueError("The PDF contains no pages")
        if page_count > int(os.getenv("MAX_PDF_PAGES", "500")):
            raise ValueError("The PDF exceeds the configured page limit")

    extractor = os.getenv("MEDASSIST_PDF_EXTRACTOR", "docling").lower()
    if extractor == "docling":
        try:
            from docling.document_converter import DocumentConverter
            with tempfile.TemporaryDirectory() as directory:
                source_path = Path(directory) / "upload.pdf"
                source_path.write_bytes(content)
                converted = DocumentConverter().convert(source_path)
                markdown = converted.document.export_to_markdown().strip()
            if markdown:
                return [Document(page_content=markdown, metadata={
                    **metadata, "filename": filename, "source_title": filename,
                    "page": None, "source_type": "uploaded_pdf", "extractor": "docling",
                })], page_count
            raise ValueError("Docling returned no extractable text")
        except ImportError:
            logger.warning("Docling is unavailable; using PyMuPDF")
        except Exception:
            if os.getenv("DOCLING_STRICT", "false").lower() == "true":
                raise
            logger.exception("Docling failed; falling back to PyMuPDF")

    with fitz.open(stream=content, filetype="pdf") as pdf:
        pages = [
            Document(page_content=page.get_text().strip(), metadata={
                **metadata, "filename": filename, "source_title": filename,
                "page": number, "source_type": "uploaded_pdf", "extractor": "pymupdf",
            })
            for number, page in enumerate(pdf, 1) if page.get_text().strip()
        ]
    if not pages:
        raise ValueError("No readable text was found in this PDF")
    return pages, page_count
