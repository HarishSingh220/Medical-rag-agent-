import pytest

from backend.document_security import validate_pdf_upload

PDF_BYTES = b"%PDF-1.7\nvalid-test-pdf-bytes"


def test_valid_pdf_returns_filename_and_sha256():
    filename, digest = validate_pdf_upload("paper.PDF", PDF_BYTES, content_type="application/pdf")
    assert filename == "paper.PDF"
    assert len(digest) == 64


@pytest.mark.parametrize("filename", ["../paper.pdf", "folder\\paper.pdf", "", "notes.txt"])
def test_rejects_unsafe_or_unsupported_filenames(filename):
    with pytest.raises(ValueError):
        validate_pdf_upload(filename, PDF_BYTES)


def test_rejects_empty_oversized_and_non_pdf_content():
    with pytest.raises(ValueError, match="empty"):
        validate_pdf_upload("paper.pdf", b"")
    with pytest.raises(ValueError, match="exceeds"):
        validate_pdf_upload("paper.pdf", PDF_BYTES, max_bytes=4)
    with pytest.raises(ValueError, match="signature"):
        validate_pdf_upload("paper.pdf", b"not a PDF document")


def test_rejects_mismatched_content_type():
    with pytest.raises(ValueError, match="content type"):
        validate_pdf_upload("paper.pdf", PDF_BYTES, content_type="text/html")
