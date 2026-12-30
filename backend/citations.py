"""Structured evidence references plus claim-level citation coverage checks.

The validator performs deterministic provenance and lexical-support screening. It
is not a clinical fact checker or a semantic entailment model; callers must not
describe a passing result as proof that a source entails every claim.
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from typing import Any, Iterable

CITATION_RE = re.compile(r"\[(S\d+)\]")
TOKEN_RE = re.compile(r"\b(?:[a-z][a-z0-9-]{2,}|\d+(?:\.\d+)?)\b", re.I)
ABSTENTION_MESSAGE = (
    "I can't provide a sufficiently supported answer from the sources available in this "
    "workspace. One or more claims could not be linked to a relevant source citation. "
    "Please add relevant papers or broaden the search."
)
_STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this", "these", "those",
    "was", "were", "are", "is", "has", "have", "had", "can", "may", "might",
    "could", "would", "should", "not", "than", "then", "into", "over", "under",
    "between", "among", "after", "before", "during", "using", "used", "use",
    "study", "studies", "paper", "papers", "result", "results", "finding",
    "findings", "reported", "shown", "showed", "suggests", "suggested",
    "indicates", "indicated", "associated", "significant", "significantly",
    "approximately", "approximately", "group", "groups", "data", "evidence",
    "based", "compared", "versus", "overall", "among", "also", "more", "less",
}
_NON_EVIDENCE_LINES = re.compile(
    r"^(?:#{1,6}\s|\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?$)",
)
_GENERIC_FRAMING = re.compile(
    r"^(?:here is|below is|in summary|to summarise|to summarize|"
    r"the following table|note: this is|this is not medical advice|"
    r"consult a qualified|please consult|i cannot provide|i can't provide)\b", re.I
)


def _source_key(source: dict[str, Any]) -> tuple:
    return (
        source.get("source_type", ""),
        source.get("title", ""),
        source.get("url", ""),
        source.get("page"),
        source.get("pmid"),
        source.get("nct_id"),
        source.get("guideline_id"),
        source.get("guideline_version"),
    )


def assign_source_ids(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    seen = set()
    for source in sources:
        clean = {
            "id": "",
            "source_type": source.get("source_type", "medical_reference"),
            "title": source.get("title") or "Untitled source",
            "url": source.get("url") or "",
            "page": source.get("page"),
            "pmid": source.get("pmid"),
            "nct_id": source.get("nct_id"),
            "publisher": source.get("publisher") or "",
            "year": source.get("year"),
            "evidence_text": str(source.get("evidence_text") or "")[:16000],
            "guideline_id": source.get("guideline_id"),
            "guideline_version": source.get("guideline_version"),
            "guideline_status": source.get("guideline_status"),
            "published_on": source.get("published_on"),
            "updated_on": source.get("updated_on"),
            "last_verified_on": source.get("last_verified_on"),
            "jurisdiction": source.get("jurisdiction"),
            "superseded_by": source.get("superseded_by"),
        }
        key = _source_key(clean)
        if key not in seen:
            seen.add(key)
            clean["id"] = f"S{len(result) + 1}"
            result.append(clean)
        elif clean["evidence_text"]:
            existing = next(item for item in result if _source_key(item) == key)
            combined = existing.get("evidence_text", "")
            existing["evidence_text"] = (combined + "\n" + clean["evidence_text"])[-16000:]
    return result


def evidence_from_documents(documents: Iterable[Any]) -> tuple[str, list[dict[str, Any]]]:
    docs = list(documents)
    raw_by_key: OrderedDict[tuple, dict[str, Any]] = OrderedDict()
    doc_keys = []
    blocks = []
    for document in docs:
        metadata = getattr(document, "metadata", {}) or {}
        title = metadata.get("source_title") or metadata.get("filename") or "Medical reference"
        page = metadata.get("page")
        url = metadata.get("url") or ""
        source_type = metadata.get("source_type") or metadata.get("category") or "medical_reference"
        raw = {
            "source_type": source_type, "title": title, "url": url, "page": page,
            "publisher": metadata.get("publisher", ""), "year": metadata.get("year"),
            "pmid": metadata.get("pmid"), "nct_id": metadata.get("nct_id"),
            "guideline_id": metadata.get("guideline_id"),
            "guideline_version": metadata.get("guideline_version"),
            "guideline_status": metadata.get("guideline_status"),
            "published_on": metadata.get("published_on"),
            "updated_on": metadata.get("updated_on"),
            "last_verified_on": metadata.get("last_verified_on"),
            "jurisdiction": metadata.get("jurisdiction"),
            "superseded_by": metadata.get("superseded_by"),
        }
        key = _source_key(raw)
        body = str(getattr(document, "page_content", "") or "").strip()
        entry = raw_by_key.setdefault(key, {**raw, "evidence_text": ""})
        if body:
            entry["evidence_text"] = (entry["evidence_text"] + "\n" + body)[-16000:]
        doc_keys.append((key, body, title, page))

    sources = assign_source_ids(raw_by_key.values())
    source_id_by_key = {_source_key(source): source["id"] for source in sources}
    for key, body, title, page in doc_keys:
        if body:
            page_label = f", page {page}" if page else ""
            blocks.append(f"[{source_id_by_key[key]}] {title}{page_label}\n{body}")
    return "\n\n---\n\n".join(blocks), sources


def _tool_payload(message: Any) -> dict[str, Any] | None:
    content = getattr(message, "content", "")
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        return None
    try:
        value = json.loads(content)
        return value if isinstance(value, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


def sources_from_tool_messages(messages: Iterable[Any]) -> list[dict[str, Any]]:
    raw = []
    for message in messages:
        if getattr(message, "type", "") != "tool":
            continue
        name = getattr(message, "name", "") or ""
        payload = _tool_payload(message)
        if not payload:
            continue
        if name == "pubmed_search":
            for paper in payload.get("papers", []) or []:
                pmid = str(paper.get("pmid") or "").strip()
                if pmid:
                    raw.append({
                        "source_type": "pubmed",
                        "title": paper.get("title") or f"PubMed record {pmid}",
                        "url": paper.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                        "pmid": pmid,
                        "publisher": paper.get("journal") or "PubMed",
                        "year": paper.get("publication_date"),
                        "evidence_text": paper.get("abstract") or "",
                    })
        elif name == "openfda_search":
            for result in payload.get("results", []) or []:
                label = result.get("generic_name") or result.get("brand_name") or "Drug label"
                evidence = " ".join(str(result.get(field) or "") for field in (
                    "indications", "warnings", "adverse_reactions", "dosage"
                ))
                raw.append({
                    "source_type": "openfda",
                    "title": f"{label} FDA drug label",
                    "url": "https://api.fda.gov/drug/label.json",
                    "publisher": "U.S. Food and Drug Administration",
                    "evidence_text": evidence,
                })
    return assign_source_ids(raw)


def merge_sources(*groups: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    raw = []
    for group in groups:
        for item in group:
            raw.append({**item, "id": ""})
    return assign_source_ids(raw)


def format_source_index(sources: Iterable[dict[str, Any]]) -> str:
    lines = []
    for source in sources:
        details = [source.get("publisher"), source.get("url")]
        if source.get("page"):
            details.append(f"page {source['page']}")
        if source.get("pmid"):
            details.append(f"PMID {source['pmid']}")
        if source.get("nct_id"):
            details.append(source["nct_id"])
        if source.get("guideline_version"):
            details.append(f"version {source['guideline_version']}")
        if source.get("guideline_status"):
            details.append(f"status {source['guideline_status']}")
        if source.get("jurisdiction"):
            details.append(f"jurisdiction {source['jurisdiction']}")
        if source.get("updated_on"):
            details.append(f"updated {source['updated_on']}")
        if source.get("last_verified_on"):
            details.append(f"verified {source['last_verified_on']}")
        suffix = " | ".join(str(item) for item in details if item)
        lines.append(f"[{source['id']}] {source['title']}" + (f" — {suffix}" if suffix else ""))
    return "\n".join(lines) or "No verified sources are available."


def _claim_items(answer: str) -> list[str]:
    claims = []
    for raw_line in (answer or "").splitlines():
        line = raw_line.strip()
        if not line or _NON_EVIDENCE_LINES.match(line):
            continue
        if line.startswith("#"):
            continue
        if line.startswith("|"):
            # Skip only a recognisable Markdown header row; unreferenced data rows
            # must be reported as uncovered claims.
            cells = [cell.strip().casefold() for cell in line.strip("|").split("|")]
            header_cells = {"paper", "source", "study", "study design", "population",
                            "intervention / exposure", "comparator", "outcomes",
                            "main findings", "limitations"}
            if not CITATION_RE.search(line) and cells and cells[0] in {"paper", "source"} and any(
                cell in header_cells for cell in cells[1:]
            ):
                continue
            parts = [line]
        else:
            line = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line)
            parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“‘\"(])", line)
        for part in parts:
            cleaned = part.strip()
            if not cleaned or _GENERIC_FRAMING.match(cleaned):
                continue
            # Avoid treating a standalone label or a two-word fragment as a claim.
            if len(TOKEN_RE.findall(CITATION_RE.sub("", cleaned))) < 4:
                continue
            claims.append(cleaned)
    return claims


def _tokens(text: str) -> set[str]:
    return {
        token.casefold() for token in TOKEN_RE.findall(CITATION_RE.sub("", text or ""))
        if token.casefold() not in _STOP_WORDS
    }


def _lexically_supported(claim: str, source: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    evidence = str(source.get("evidence_text") or "")
    if not evidence.strip():
        return False, {"source_id": source.get("id"), "reason": "source_has_no_evidence_text"}
    claim_terms = _tokens(claim)
    evidence_terms = _tokens(evidence)
    if not claim_terms:
        return False, {"source_id": source.get("id"), "reason": "claim_has_no_content_terms"}
    overlap = sorted(claim_terms & evidence_terms)
    claim_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", claim))
    evidence_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", evidence))
    number_mismatch = bool(claim_numbers and not claim_numbers.issubset(evidence_numbers))
    ratio = len(overlap) / max(len(claim_terms), 1)
    # This is intentionally a conservative lexical plausibility check, not NLI.
    supported = len(overlap) >= min(2, len(claim_terms)) and ratio >= 0.08 and not number_mismatch
    return supported, {
        "source_id": source.get("id"),
        "overlap_terms": overlap,
        "overlap_ratio": round(ratio, 3),
        "number_mismatch": number_mismatch,
        "reason": "lexical_support" if supported else "weak_lexical_support",
    }


def validate_citations(
    answer: str,
    sources: Iterable[dict[str, Any]],
    *,
    requires_citations: bool = True,
    min_distinct_sources: int = 1,
) -> dict[str, Any]:
    """Validate coverage, reference resolution and lexical support per answer claim."""
    source_list = list(sources)
    if not requires_citations:
        return {
            "valid": True, "answer": answer, "citation_ids": [],
            "reason": "citations_not_required", "claims_checked": 0,
        }
    if not source_list:
        return {"valid": False, "answer": ABSTENTION_MESSAGE, "citation_ids": [], "reason": "no_sources"}

    unique_documents = {
        (source.get("source_type"), source.get("title"), source.get("url"), source.get("nct_id"))
        for source in source_list
    }
    if len(unique_documents) < min_distinct_sources:
        return {
            "valid": False, "answer": ABSTENTION_MESSAGE, "citation_ids": [],
            "reason": "insufficient_distinct_sources", "claims_checked": 0,
        }

    claims = _claim_items(answer)
    cited = list(dict.fromkeys(CITATION_RE.findall(answer or "")))
    available = {str(source.get("id")): source for source in source_list if source.get("id")}
    unknown = sorted(set(cited) - set(available))
    if unknown:
        return {
            "valid": False, "answer": ABSTENTION_MESSAGE, "citation_ids": cited,
            "reason": "unknown_citations", "unknown_citations": unknown,
            "claims_checked": len(claims),
        }
    if not claims:
        return {
            "valid": False, "answer": ABSTENTION_MESSAGE, "citation_ids": cited,
            "reason": "no_verifiable_claims", "claims_checked": 0,
        }

    claim_results = []
    uncovered = []
    unsupported = []
    for claim in claims:
        ids = list(dict.fromkeys(CITATION_RE.findall(claim)))
        if not ids:
            uncovered.append(claim)
            claim_results.append({"claim": claim, "valid": False, "reason": "missing_claim_citation"})
            continue
        checks = [_lexically_supported(claim, available[source_id]) for source_id in ids]
        supported = [detail for ok, detail in checks if ok]
        if not supported:
            unsupported.append(claim)
            claim_results.append({
                "claim": claim, "valid": False, "reason": "no_cited_source_lexically_supports_claim",
                "source_checks": [detail for _, detail in checks],
            })
        else:
            claim_results.append({
                "claim": claim, "valid": True, "supporting_sources": [item["source_id"] for item in supported],
            })

    if uncovered:
        reason = "uncovered_claims"
    elif unsupported:
        reason = "unsupported_citations"
    else:
        reason = "claim_coverage_and_lexical_support_passed"
    valid = not uncovered and not unsupported
    return {
        "valid": valid,
        "answer": answer if valid else ABSTENTION_MESSAGE,
        "citation_ids": cited,
        "reason": reason,
        "claims_checked": len(claims),
        "uncovered_claims": uncovered,
        "unsupported_claims": unsupported,
        "claim_results": claim_results,
    }
