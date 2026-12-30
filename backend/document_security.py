"""Boundary validation for user-supplied PDF uploads."""
from __future__ import annotations

import hashlib
from pathlib import PurePath

DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {"", "application/pdf", "application/x-pdf", "application/octet-stream"}


def validate_pdf_upload(
    filename: str,
    content: bytes,
    *,
    content_type: str | None = None,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> tuple[str, str]:
    """Validate filename, size and PDF signature; return safe name and SHA-256.

    Parsing and page-count validation are performed with PyMuPDF by the caller.
    """
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("A filename is required")
    if "/" in filename or "\\" in filename or "\x00" in filename:
        raise ValueError("The filename must not contain a path")

    safe_name = PurePath(filename.strip()).name
    if safe_name in {".", ".."} or len(safe_name) > 180:
        raise ValueError("The filename is invalid or too long")
    if not safe_name.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are supported")
    if not isinstance(content, bytes) or not content:
        raise ValueError("The uploaded PDF is empty")
    if len(content) > max_bytes:
        raise ValueError(f"The PDF exceeds the {max_bytes // (1024 * 1024)} MB upload limit")

    mime = (content_type or "").strip().lower()
    if mime not in ALLOWED_CONTENT_TYPES:
        raise ValueError("The uploaded file must have a PDF content type")
    if b"%PDF-" not in content[:1024]:
        raise ValueError("The uploaded file does not have a valid PDF signature")

    return safe_name, hashlib.sha256(content).hexdigest()
