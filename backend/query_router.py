"""Low-cost intent routing: reserve retrieval for evidence-seeking queries."""
from __future__ import annotations

import re
from typing import Literal, TypedDict

RouteType = Literal["direct", "research", "clinical_trials", "compare", "guideline"]


class RouteDecision(TypedDict):
    route_type: RouteType
    requires_retrieval: bool
    reason: str


_SMALL_TALK = re.compile(
    r"^(?:hi|hello|hey|good morning|good afternoon|good evening|"
    r"thanks|thank you|thx|bye|goodbye|how are you|are you there)[!.? ]*$",
    re.IGNORECASE,
)
_META = re.compile(
    r"^(?:what can you do|who are you|what is medassist|how does this app work|"
    r"help|show me the features)[!.? ]*$",
    re.IGNORECASE,
)
_PRIOR_TURN_TRANSFORM = re.compile(
    r"\b(?:rewrite|rephrase|shorten|simplify|summari[sz]e|format)\b.*"
    r"\b(?:above|previous|last answer|your response|our conversation)\b",
    re.IGNORECASE,
)
_NON_MEDICAL_WORK = re.compile(
    r"\b(?:python|javascript|typescript|react|fastapi|langgraph|langchain|"
    r"git|github|leetcode|binary search|linked list|operating system|"
    r"database|sql|api design|machine learning|deep learning|rag architecture|"
    r"debug|stack trace|write an email|resume|cover letter|poem|joke)\b",
    re.IGNORECASE,
)
_TRIALS = re.compile(
    r"\b(?:clinical trials?|trial registry|nct\d{8})\b", re.IGNORECASE
)
_COMPARE = re.compile(
    r"\b(?:compare|comparison|side[- ]by[- ]side|differences between)\b",
    re.IGNORECASE,
)
_GUIDELINE = re.compile(
    r"\b(?:clinical guidelines?|practice guidelines?|guideline recommendations?|"
    r"care pathways?|consensus statement)\b", re.IGNORECASE
)


def classify_query(query: str) -> RouteDecision:
    """Classify the request without an extra LLM call or retrieval.

    Only clearly conversational, app-meta, prior-answer editing, and explicitly
    non-medical engineering/study requests bypass evidence retrieval. Unknown
    queries default to the medical research route (fail closed toward evidence).
    """
    text = " ".join((query or "").split()).strip()
    if not text:
        return {"route_type": "direct", "requires_retrieval": False, "reason": "empty"}
    if _SMALL_TALK.fullmatch(text):
        return {"route_type": "direct", "requires_retrieval": False, "reason": "small_talk"}
    if _META.fullmatch(text) or _PRIOR_TURN_TRANSFORM.search(text):
        return {"route_type": "direct", "requires_retrieval": False, "reason": "conversation_meta"}
    if _NON_MEDICAL_WORK.search(text) and not re.search(
        r"\b(?:patient|disease|drug|medicine|clinical|medical|health|symptom|"
        r"treatment|diagnosis|trial|paper|study|guideline|evidence|pubmed)\b",
        text,
        re.IGNORECASE,
    ):
        return {"route_type": "direct", "requires_retrieval": False, "reason": "non_medical_task"}
    if _TRIALS.search(text):
        return {"route_type": "clinical_trials", "requires_retrieval": True, "reason": "trial_search"}
    if _COMPARE.search(text):
        return {"route_type": "compare", "requires_retrieval": True, "reason": "paper_comparison"}
    if _GUIDELINE.search(text):
        return {"route_type": "guideline", "requires_retrieval": True, "reason": "guideline_request"}
    return {"route_type": "research", "requires_retrieval": True, "reason": "evidence_query"}
