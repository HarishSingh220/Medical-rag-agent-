import json
from types import SimpleNamespace

from backend.paper_comparison import (
    NOT_REPORTED,
    build_comparison_context,
    extract_study_fields,
    documents_from_tool_messages,
)


def test_extracts_study_design_population_intervention_comparator_and_outcomes():
    abstract = """Study design: Randomized controlled trial
Population: Adults with type 2 diabetes (n=120)
Intervention: Metformin plus lifestyle intervention
Comparator: Placebo plus standard care
Outcomes: Change in HbA1c at 24 weeks
Results: The intervention group had lower HbA1c at 24 weeks.
Limitations: Single-centre study with short follow-up."""
    fields = extract_study_fields(abstract)
    assert fields["study_design"] == "Randomized controlled trial"
    assert fields["population"].startswith("Adults with type 2 diabetes")
    assert fields["intervention"] == "Metformin plus lifestyle intervention"
    assert fields["comparator"] == "Placebo plus standard care"
    assert fields["outcomes"] == "Change in HbA1c at 24 weeks"
    assert fields["main_findings"].startswith("The intervention group")
    assert fields["limitations"].startswith("Single-centre")


def test_missing_fields_are_not_inferred():
    fields = extract_study_fields("A study was conducted in adults.")
    assert fields["intervention"] == NOT_REPORTED
    assert fields["comparator"] == NOT_REPORTED
    assert fields["outcomes"] == NOT_REPORTED


def test_metadata_fields_take_precedence_over_heuristics():
    fields = extract_study_fields(
        "The report says participants received treatment.",
        {"study_design": "Pragmatic trial", "population": "Adults aged 65+"},
    )
    assert fields["study_design"] == "Pragmatic trial"
    assert fields["population"] == "Adults aged 65+"


def test_comparison_groups_chunks_by_paper_and_produces_structured_table():
    docs = [
        SimpleNamespace(page_content="Study design: Randomized controlled trial\nPopulation: Adults with diabetes\nIntervention: Drug A\nComparator: Placebo\nOutcomes: HbA1c at 12 weeks", metadata={"filename":"paper-a.pdf"}),
        SimpleNamespace(page_content="Results: Drug A lowered HbA1c at 12 weeks.", metadata={"filename":"paper-a.pdf"}),
        SimpleNamespace(page_content="Study design: Prospective cohort study\nPopulation: Adults with diabetes\nIntervention: Lifestyle programme\nComparator: Usual care\nOutcomes: Cardiovascular events", metadata={"filename":"paper-b.pdf"}),
    ]
    sources = [
        {"id":"S1","title":"Paper A","url":"https://example.org/a"},
        {"id":"S2","title":"Paper B","url":"https://example.org/b"},
    ]
    # Add source titles to metadata so the evidence identity matches source records.
    docs[0].metadata["source_title"] = "Paper A"
    docs[1].metadata["source_title"] = "Paper A"
    docs[2].metadata["source_title"] = "Paper B"
    table, records = build_comparison_context(docs, sources)
    assert len(records) == 2
    assert "| Study design | Population |" in table
    assert "Randomized controlled trial" in table
    assert "Prospective cohort study" in table
    assert "[S1]" in table and "[S2]" in table


def test_single_paper_does_not_claim_a_comparison():
    docs = [SimpleNamespace(page_content="Population: Adults", metadata={"filename":"one.pdf"})]
    table, records = build_comparison_context(docs, [])
    assert len(records) == 1
    assert "Fewer than two distinct source documents" in table


def test_pubmed_tool_abstracts_are_converted_to_comparison_documents():
    payload = {
        "papers": [
            {
                "title": "Trial A",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1/",
                "journal": "Journal A",
                "publication_date": "2024",
                "abstract": "Study design: Randomized controlled trial\\nPopulation: Adults with diabetes\\nIntervention: Drug A\\nComparator: Placebo\\nOutcomes: HbA1c at 12 weeks",
            },
            {
                "title": "Trial B",
                "url": "https://pubmed.ncbi.nlm.nih.gov/2/",
                "journal": "Journal B",
                "publication_date": "2025",
                "abstract": "Study design: Prospective cohort study\\nPopulation: Adults with diabetes\\nIntervention: Lifestyle programme\\nComparator: Usual care\\nOutcomes: Cardiovascular events",
            },
        ]
    }
    message = SimpleNamespace(type="tool", name="pubmed_search", content=json.dumps(payload))
    documents = documents_from_tool_messages([message])
    sources = [
        {"id":"S1","title":"Trial A","url":"https://pubmed.ncbi.nlm.nih.gov/1/"},
        {"id":"S2","title":"Trial B","url":"https://pubmed.ncbi.nlm.nih.gov/2/"},
    ]
    table, records = build_comparison_context(documents, sources)
    assert len(records) == 2
    assert "Randomized controlled trial" in table
    assert "Prospective cohort study" in table
    assert "[S1]" in table and "[S2]" in table
