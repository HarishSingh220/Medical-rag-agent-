from backend.clinical_trials import extract_trial_condition, normalise_study


def test_extract_trial_condition_removes_search_words():
    assert extract_trial_condition("Find clinical trials for sepsis") == "sepsis"


def test_normalise_study_maps_public_api_fields_to_stable_shape():
    study = normalise_study({
        "protocolSection": {
            "identificationModule": {"nctId": "NCT01234567", "briefTitle": "Study title"},
            "statusModule": {"overallStatus": "RECRUITING", "startDateStruct": {"date": "2025-01"}},
            "designModule": {"studyType": "INTERVENTIONAL", "phases": ["PHASE2"]},
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "University"}},
            "descriptionModule": {"briefSummary": "A short study summary"},
            "conditionsModule": {"conditions": ["Sepsis"]},
            "armsInterventionsModule": {"interventions": [{"name": "Drug A"}]},
            "outcomesModule": {"primaryOutcomes": [{"measure": "28-day mortality"}]},
        }
    })
    assert study["nct_id"] == "NCT01234567"
    assert study["status"] == "RECRUITING"
    assert study["interventions"] == ["Drug A"]
    assert study["url"] == "https://clinicaltrials.gov/study/NCT01234567"
