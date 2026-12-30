import pytest

from backend.query_router import classify_query


@pytest.mark.parametrize("query", [
    "Hi there",
    "Thanks!",
    "Who are you?",
    "Can you shorten your previous answer?",
    "Explain Python list comprehensions",
    "How does gradient descent work?",
    "Debug this FastAPI endpoint",
    "Build a patient scheduling app in React",
    "What is the capital of France?",
    "Explain Newton's laws",
])
def test_conversational_and_non_medical_queries_skip_retrieval(query):
    decision = classify_query(query)
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


@pytest.mark.parametrize("query", [
    "What are the treatment options for hypertension?",
    "Can metformin cause gastrointestinal side effects?",
    "How is sepsis diagnosed?",
    "What is the prognosis for adults with heart failure?",
    "What evidence supports screening for colorectal cancer?",
    "Summarise a randomised controlled trial of a vaccine",
    "Compare randomised controlled trials for hypertension",
    "Find clinical trials for non-small cell lung cancer",
    "What do clinical practice guidelines say about sepsis?",
    "Explain the hazard ratio reported in this diabetes study",
])
def test_medical_and_evidence_queries_do_not_bypass_retrieval(query):
    decision = classify_query(query)
    assert decision["requires_retrieval"] is True


def test_small_talk_skips_retrieval():
    decision = classify_query("Thanks!")
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


def test_engineering_question_skips_medical_retrieval():
    decision = classify_query("How do I debug a FastAPI endpoint?")
    assert decision["route_type"] == "direct"


def test_clinical_trial_request_uses_registry_route():
    decision = classify_query("Find clinical trials for non-small cell lung cancer")
    assert decision["route_type"] == "clinical_trials"


def test_paper_comparison_uses_comparison_route():
    decision = classify_query("Compare these two research papers on diabetes")
    assert decision["route_type"] == "compare"


def test_guideline_request_uses_guideline_route():
    decision = classify_query("What do the clinical practice guidelines say about sepsis?")
    assert decision["route_type"] == "guideline"


def test_explicit_software_task_about_medical_data_skips_rag():
    decision = classify_query("Can I use Python to compare outcomes in diabetes trials?")
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


def test_medical_comparison_without_a_coding_request_uses_retrieval():
    decision = classify_query("Compare clinical trial outcomes for diabetes.")
    assert decision["route_type"] == "compare"
    assert decision["requires_retrieval"] is True


def test_software_task_with_explicit_clinical_action_keeps_evidence_route():
    decision = classify_query("Write a Python script to calculate insulin dosage")
    assert decision["requires_retrieval"] is True


def test_medical_platform_build_request_can_bypass_retrieval():
    decision = classify_query("Build an API for a clinical trial management dashboard")
    assert decision["route_type"] == "direct"
    assert decision["requires_retrieval"] is False


def test_dosage_calculator_code_is_not_misrouted_as_generic_software():
    decision = classify_query("Write a Python script to calculate insulin dosage")
    assert decision["requires_retrieval"] is True


def test_software_for_a_clinic_is_direct_but_medical_questions_are_not():
    assert classify_query("Build a patient scheduling app in React")["requires_retrieval"] is False
    assert classify_query("How should a patient with sepsis be treated?")["requires_retrieval"] is True


def test_unknown_query_uses_conservative_medical_default():
    decision = classify_query("Can you explain this?")
    assert decision["route_type"] == "research"
    assert decision["requires_retrieval"] is True
