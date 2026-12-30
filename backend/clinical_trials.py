"""ClinicalTrials.gov API v2 client and citation-ready study normalisation."""
from __future__ import annotations

import logging
import re
from typing import Any

import requests

logger = logging.getLogger(__name__)
API_URL = "https://clinicaltrials.gov/api/v2/studies"
STUDY_URL = "https://clinicaltrials.gov/study/{nct_id}"


def extract_trial_condition(query: str) -> str:
    condition = re.sub(r"\b(?:please\s+)?(?:find|search|show|list)\b", " ", query, flags=re.I)
    condition = re.sub(r"\bclinical\s+trials?\b", " ", condition, flags=re.I)
    condition = re.sub(r"\b(?:for|about|on|in|related to)\b", " ", condition, flags=re.I)
    condition = re.sub(r"\b(?:recruiting|active|completed|interventional|observational)\b", " ", condition, flags=re.I)
    return " ".join(condition.split()).strip(" ?.,:;") or query.strip()


def normalise_study(record: dict[str, Any]) -> dict[str, Any]:
    protocol = record.get("protocolSection") or {}
    ident = protocol.get("identificationModule") or {}
    status = protocol.get("statusModule") or {}
    design = protocol.get("designModule") or {}
    sponsor = protocol.get("sponsorCollaboratorsModule") or {}
    description = protocol.get("descriptionModule") or {}
    conditions = protocol.get("conditionsModule") or {}
    interventions = protocol.get("armsInterventionsModule") or {}
    outcomes = protocol.get("outcomesModule") or {}
    nct_id = str(ident.get("nctId") or "").strip()
    primary = outcomes.get("primaryOutcomes") or []
    return {
        "nct_id": nct_id,
        "title": ident.get("briefTitle") or ident.get("officialTitle") or "Untitled study",
        "status": status.get("overallStatus") or "Not reported",
        "phase": ", ".join(design.get("phases") or []) or "Not applicable / not reported",
        "study_type": design.get("studyType") or "Not reported",
        "sponsor": (sponsor.get("leadSponsor") or {}).get("name") or "Not reported",
        "conditions": conditions.get("conditions") or [],
        "interventions": [item.get("name", "") for item in interventions.get("interventions") or [] if item.get("name")],
        "primary_outcomes": [item.get("measure", "") for item in primary if item.get("measure")],
        "start_date": (status.get("startDateStruct") or {}).get("date"),
        "completion_date": (status.get("completionDateStruct") or {}).get("date"),
        "summary": (description.get("briefSummary") or "")[:1800],
        "url": STUDY_URL.format(nct_id=nct_id) if nct_id else "",
    }


def search_clinical_trials(condition: str, *, page_size: int = 5) -> dict[str, Any]:
    """Search the official ClinicalTrials.gov v2 API; returns compact public study records."""
    clean = " ".join((condition or "").split()).strip()
    if not clean:
        return {"query": clean, "studies": [], "error": "Enter a condition or intervention to search."}
    limit = min(max(int(page_size), 1), 20)
    try:
        response = requests.get(
            API_URL,
            params={"query.cond": clean, "pageSize": limit, "format": "json"},
            headers={"User-Agent": "MedAssistResearch/2.0 (educational research application)"},
            timeout=(5, 20),
        )
        response.raise_for_status()
        payload = response.json()
        studies = [
            study for study in (normalise_study(item) for item in payload.get("studies", []))
            if study["nct_id"]
        ]
        return {"query": clean, "studies": studies, "total_count": payload.get("totalCount")}
    except (requests.RequestException, ValueError, TypeError):
        logger.exception("ClinicalTrials.gov search failed for query %r", clean)
        return {"query": clean, "studies": [], "error": "ClinicalTrials.gov is unavailable right now. Please retry later."}


def trial_sources(studies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    for study in studies:
        sources.append({
            "id": "",
            "source_type": "clinical_trial",
            "title": study.get("title") or study.get("nct_id") or "Clinical trial",
            "url": study.get("url") or "",
            "nct_id": study.get("nct_id"),
            "publisher": "ClinicalTrials.gov",
            "evidence_text": " ".join(str(study.get(field) or "") for field in ("title", "status", "phase", "study_type", "sponsor", "summary", "conditions", "interventions", "primary_outcomes")),
            "year": None,
            "page": None,
        })
    return sources
