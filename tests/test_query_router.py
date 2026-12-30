from backend.query_router import classify_query


def test_small_talk_skips_retrieval():
    decision = classify_query("Thanks!")
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


def test_engineering_question_skips_medical_retrieval():
    decision = classify_query("How do I debug a FastAPI endpoint?")
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


def test_clinical_trial_request_uses_registry_route():
    decision = classify_query("Find clinical trials for non-small cell lung cancer")
    assert decision["route_type"] == "clinical_trials"
    assert decision["requires_retrieval"] is True


def test_paper_comparison_uses_comparison_route():
    decision = classify_query("Compare these two research papers")
    assert decision["route_type"] == "compare"


def test_guideline_request_uses_guideline_route():
    decision = classify_query("What do the clinical practice guidelines say about sepsis?")
    assert decision["route_type"] == "guideline"


def test_unknown_medical_query_defaults_to_evidence_retrieval():
    decision = classify_query("Does metformin affect longevity?")
    assert decision["route_type"] == "research"
    assert decision["requires_retrieval"] is True
