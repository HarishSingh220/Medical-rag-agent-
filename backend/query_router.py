"""Conservative medical-intent routing without an extra LLM or retrieval call."""
from __future__ import annotations

import re
from typing import Literal, TypedDict

RouteType = Literal["direct", "research", "clinical_trials", "compare", "guideline"]


class RouteDecision(TypedDict):
    route_type: RouteType
    requires_retrieval: bool
    reason: str
    confidence: float


_SMALL_TALK = re.compile(
    r"^(?:hi(?: there)?|hello(?: there)?|hey(?: there)?|good morning|good afternoon|good evening|"
    r"thanks|thank you|thx|bye|goodbye|how are you|are you there)[!.? ]*$", re.I
)
_META = re.compile(
    r"^(?:what can you do|who are you|what is medassist|how does this app work|"
    r"help|show me the features)[!.? ]*$", re.I
)
_PRIOR_TURN_TRANSFORM = re.compile(
    r"\b(?:rewrite|rephrase|shorten|simplify|summari[sz]e|format|translate)\b.*"
    r"\b(?:above|previous|last answer|your response|our conversation|that answer)\b", re.I
)

# These are high-precision signals that the user is asking about software,
# programming, engineering, or a non-medical academic topic.
_NON_MEDICAL_SIGNALS = re.compile(
    r"\b(?:python|javascript|typescript|react|fastapi|langgraph|langchain|"
    r"git|github|leetcode|binary search|linked list|operating system|"
    r"database|sql|api design|machine learning|deep learning|neural network|"
    r"transformer model|backpropagation|gradient descent|linear regression|"
    r"computer vision|retrieval augmented generation|\brag\b|large language model|\bllm\b|"
    r"vector database|embedding model|prompt engineering|software engineering|"
    r"programming language|data science|debug(?:ging)?|stack trace|code review|write code|"
    r"implement (?:a|the) (?:function|class|api|component)|"
    r"data structure|algorithm|compiler|network protocol|"
    r"write an email|resume|cover letter|poem|joke|recipe|travel itinerary|"
    r"weather forecast|football|cricket|basketball)\b", re.I
)
_EXPLICIT_SOFTWARE_REQUEST = re.compile(
    r"\b(?:(?:write|debug|fix|implement|build|create|optimize|refactor|"
    r"explain|review|test|run|use)\b.{0,55}\b(?:code|script|query|function|"
    r"class|endpoint|schema|component|api|app|website|frontend|backend|dashboard|sql|python|javascript|typescript)|"
    r"(?:sql query|database schema|python script|react component|api endpoint))\b", re.I
)
_STRONG_MEDICAL_INTENT = re.compile(
    r"\b(?:diagnos(?:e|is|tic)|treat(?:ment)?|prescrib(?:e|ing|ed)|"
    r"dosage|dose|medication|drug interaction|side effect|adverse event|"
    r"symptom|prognosis|therapy|clinical outcome|mortality|dose|dosage|"
    r"drug interaction|vaccine recommendation|screening recommendation|"
    r"diabetes|cancer|hypertension|sepsis|heart failure|stroke|oncology|"
    r"clinical trial|medical evidence|clinical evidence|drug efficacy)\b", re.I
)
_GENERAL_KNOWLEDGE = re.compile(
    r"\b(?:photosynthesis|gravity|newton'?s laws?|capital of|world war|"
    r"history of (?:rome|ancient egypt|the internet)|calculus|geometry|"
    r"basic algebra|economic inflation|supply and demand|"
    r"who was (?:einstein|shakespeare)|capitalism|democracy)\b", re.I
)
_NON_MEDICAL_TASK_VERBS = re.compile(
    r"\b(?:debug|implement|refactor|compile|execute|format|write code|"
    r"fix this function|explain this algorithm|solve this leetcode)\b", re.I
)

# Broad enough to cover clinical, biomedical, pharmacological and evidence
# appraisal wording; these signals override incidental programming vocabulary.
_MEDICAL_SIGNALS = re.compile(
    r"\b(?:medical|medicine|medicines|biomedical|clinical|patient|patients|"
    r"disease|disorder|syndrome|condition|symptom|symptoms|diagnosis|diagnostic|"
    r"treatment|therapy|therapeutic|drug|drugs|medication|medications|"
    r"pharmacology|dose|dosage|adverse event|side effect|toxicity|"
    r"vaccine|vaccination|infection|infectious|cancer|tumou?r|oncology|"
    r"diabetes|hypertension|cardiovascular|heart failure|stroke|sepsis|"
    r"mortality|morbidity|prognosis|pathology|physiology|clinical outcome|"
    r"healthcare|health care|public health|epidemiology|screening|"
    r"clinical evidence|medical evidence|pubmed|openfda|nct\d{8})\b", re.I
)
_EVIDENCE_SIGNALS = re.compile(
    r"\b(?:systematic review|meta-analysis|randomi[sz]ed controlled trial|"
    r"rct|cohort study|case-control study|cross-sectional study|"
    r"clinical study|research paper|medical paper|biomedical paper|"
    r"evidence base|evidence-based|hazard ratio|odds ratio|risk ratio|"
    r"confidence interval|sensitivity and specificity|number needed to treat|"
    r"nnt|clinical endpoint|primary endpoint|adverse reaction)\b", re.I
)
_TRIALS = re.compile(r"\b(?:clinical trials?|trial registry|nct\d{8})\b", re.I)
_COMPARE = re.compile(
    r"\b(?:compare|comparison|side[- ]by[- ]side|differences between|"
    r"contrast|versus|vs\.?)\b", re.I
)
_GUIDELINE = re.compile(
    r"\b(?:clinical guidelines?|practice guidelines?|guideline recommendations?|"
    r"care pathways?|consensus statement|standard of care)\b", re.I
)


def _decision(route: RouteType, reason: str, confidence: float) -> RouteDecision:
    return {
        "route_type": route,
        "requires_retrieval": route != "direct",
        "reason": reason,
        "confidence": confidence,
    }


def classify_query(query: str) -> RouteDecision:
    """Route clear conversational/non-medical turns directly.

    Ambiguous queries that contain medical/evidence signals are sent to evidence
    retrieval. Ambiguous queries without such signals default to a direct answer,
    avoiding expensive RAG for unrelated general questions. The router is
    deterministic and intentionally does not claim calibrated ML confidence.
    """
    text = " ".join((query or "").split()).strip()
    if not text:
        return _decision("direct", "empty", 1.0)
    if _SMALL_TALK.fullmatch(text):
        return _decision("direct", "small_talk", 1.0)
    if _META.fullmatch(text) or _PRIOR_TURN_TRANSFORM.search(text):
        return _decision("direct", "conversation_meta", 0.99)

    # Explicit software-building tasks are direct-answer work even when their
    # product happens to serve a hospital or patients. Strong clinical asks
    # (e.g. dosage, treatment or symptoms) still take the evidence route.
    if _EXPLICIT_SOFTWARE_REQUEST.search(text) and not _STRONG_MEDICAL_INTENT.search(text):
        return _decision("direct", "explicit_software_task", 0.94)

    medical_signal = bool(_MEDICAL_SIGNALS.search(text) or _EVIDENCE_SIGNALS.search(text))
    guideline_signal = bool(_GUIDELINE.search(text))
    trial_signal = bool(_TRIALS.search(text))

    if medical_signal or guideline_signal or trial_signal:
        if guideline_signal:
            return _decision("guideline", "medical_guideline_signal", 0.98)
        if trial_signal:
            return _decision("clinical_trials", "clinical_trial_signal", 0.99)
        if _COMPARE.search(text):
            return _decision("compare", "medical_comparison_signal", 0.96)
        return _decision("research", "medical_or_evidence_signal", 0.90)

    # Non-medical task hints only bypass retrieval when the request clearly
    # belongs to another domain. Words such as "model", "study" or "paper" alone
    # are not enough to bypass medical retrieval.
    if _NON_MEDICAL_SIGNALS.search(text) or _NON_MEDICAL_TASK_VERBS.search(text):
        return _decision("direct", "explicit_non_medical_task", 0.96)
    if _GENERAL_KNOWLEDGE.search(text):
        return _decision("direct", "general_knowledge_request", 0.90)

    if _COMPARE.search(text) and re.search(
        r"\b(?:papers?|studies|trials?|articles?|clinical evidence)\b", text, re.I
    ):
        return _decision("research", "ambiguous_evidence_comparison", 0.72)

    # This is a medical research assistant. Unclassified queries are treated as
    # potentially evidence-seeking instead of silently answering medical claims
    # from the model's parametric memory.
    return _decision("research", "conservative_medical_default", 0.55)
