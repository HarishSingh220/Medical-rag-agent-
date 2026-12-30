from types import SimpleNamespace

from backend.citations import evidence_from_documents, validate_citations


def _source(evidence, source_id="S1", title="Metformin diabetes trial"):
    return {
        "id": source_id, "source_type": "pubmed", "title": title,
        "url": "https://example.org/paper",
        "evidence_text": evidence,
    }


def test_document_evidence_carries_internal_support_text_and_page_reference():
    document = SimpleNamespace(
        page_content="A trial reported lower HbA1c.",
        metadata={"filename": "trial.pdf", "page": 4, "category": "user_upload"},
    )
    context, sources = evidence_from_documents([document])
    assert "[S1] trial.pdf, page 4" in context
    assert sources[0]["id"] == "S1"
    assert sources[0]["page"] == 4
    assert "lower HbA1c" in sources[0]["evidence_text"]


def test_valid_citation_resolves_and_lexically_supports_claim():
    evidence = (
        "In adults with type 2 diabetes, metformin reduced HbA1c levels "
        "after 24 weeks of treatment."
    )
    answer = "Metformin reduced HbA1c levels in adults with type 2 diabetes after 24 weeks [S1]."
    result = validate_citations(answer, [_source(evidence)])
    assert result["valid"] is True
    assert result["reason"] == "claim_coverage_and_lexical_support_passed"
    assert result["claims_checked"] == 1


def test_every_factual_sentence_requires_its_own_citation():
    evidence = "Metformin reduced HbA1c in adults with type 2 diabetes."
    answer = (
        "Metformin reduced HbA1c in adults with type 2 diabetes [S1]. "
        "It also reduced cardiovascular mortality."
    )
    result = validate_citations(answer, [_source(evidence)])
    assert result["valid"] is False
    assert result["reason"] == "uncovered_claims"
    assert len(result["uncovered_claims"]) == 1


def test_citation_to_unrelated_source_is_rejected():
    unrelated = "Smoking cessation was associated with lower stroke risk in older adults."
    answer = "Metformin reduced HbA1c in patients with diabetes [S1]."
    result = validate_citations(answer, [_source(unrelated)])
    assert result["valid"] is False
    assert result["reason"] == "unsupported_citations"


def test_numeric_claim_must_match_cited_source():
    evidence = "Metformin reduced HbA1c after 24 weeks in adults with type 2 diabetes."
    answer = "Metformin reduced HbA1c after 12 weeks in adults with type 2 diabetes [S1]."
    result = validate_citations(answer, [_source(evidence)])
    assert result["valid"] is False
    assert result["reason"] == "unsupported_citations"


def test_unknown_source_ids_are_rejected():
    result = validate_citations(
        "Metformin reduced HbA1c in adults with diabetes [S9].",
        [_source("Metformin reduced HbA1c in adults with diabetes.")],
    )
    assert result["valid"] is False
    assert result["reason"] == "unknown_citations"


def test_comparison_requires_two_distinct_source_documents():
    first = _source("Metformin reduced HbA1c in adults with diabetes.", title="Paper A")
    answer = "Metformin reduced HbA1c in adults with diabetes [S1]."
    result = validate_citations(answer, [first], min_distinct_sources=2)
    assert result["reason"] == "insufficient_distinct_sources"


def test_comparison_table_data_rows_require_citations():
    first = _source("Randomized controlled trial in adults with diabetes.", title="Paper A")
    answer = (
        "| Paper | Study design | Population |\n"
        "| --- | --- | --- |\n"
        "| Paper A | Randomized controlled trial | Adults with diabetes |"
    )
    result = validate_citations(answer, [first])
    assert result["valid"] is False
    assert result["reason"] == "uncovered_claims"


def test_direct_answer_does_not_require_citations():
    result = validate_citations("Hello there.", [], requires_citations=False)
    assert result["valid"] is True
