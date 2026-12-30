from types import SimpleNamespace

from backend.citations import evidence_from_documents, validate_citations


def test_document_evidence_gets_stable_structured_source_ids():
    document = SimpleNamespace(
        page_content="A trial reported an outcome.",
        metadata={"filename": "trial.pdf", "page": 4, "category": "user_upload"},
    )
    context, sources = evidence_from_documents([document])
    assert "[S1] trial.pdf, page 4" in context
    assert sources[0]["id"] == "S1"
    assert sources[0]["page"] == 4


def test_valid_citation_resolves_to_supplied_source():
    sources = [{"id": "S1", "source_type": "pubmed", "title": "Paper", "url": "https://example.org"}]
    result = validate_citations("The study reports an effect [S1].", sources)
    assert result["valid"] is True
    assert result["citation_ids"] == ["S1"]


def test_unknown_or_missing_citations_abstain():
    sources = [{"id": "S1", "source_type": "pubmed", "title": "Paper"}]
    assert validate_citations("Unsupported claim [S9].", sources)["valid"] is False
    assert validate_citations("Unsupported claim.", sources)["reason"] == "missing_citations"


def test_comparison_requires_two_distinct_sources():
    sources = [{"id": "S1", "source_type": "pdf", "title": "Same paper", "page": 1}]
    result = validate_citations("Comparison [S1].", sources, min_distinct_sources=2)
    assert result["reason"] == "insufficient_distinct_sources"


def test_direct_answer_does_not_require_citations():
    result = validate_citations("Hello there.", [], requires_citations=False)
    assert result["valid"] is True
