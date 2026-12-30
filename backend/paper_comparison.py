"""Deterministic study-field extraction for side-by-side paper comparison.

These extractors only populate fields when the source text or metadata contains an
explicit signal. They do not infer missing populations, interventions or outcomes.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from collections import OrderedDict
from typing import Any, Iterable

NOT_REPORTED = "Not reported"

_LABELS = (
    "population|participants|patients|study design|design|intervention|exposure|"
    "comparator|control|outcomes?|primary endpoint|primary outcome|results?|findings|"
    "conclusions?|limitations?"
)


def _clean(value: str | None, limit: int = 500) -> str:
    if not value:
        return NOT_REPORTED
    value = re.sub(r"\s+", " ", value).strip(" \t\r\n:;-")
    return value[:limit] if value else NOT_REPORTED


def _labelled(text: str, labels: str) -> str | None:
    match = re.search(
        rf"(?im)^\s*(?:{labels})\s*[:\-]\s*(.+?)"
        rf"(?=\n\s*(?:{_LABELS})\s*[:\-]|\n\s*\n|$)",
        text,
    )
    return _clean(match.group(1)) if match else None


def _first(patterns: tuple[str, ...], text: str, flags: int = re.I) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            return _clean(match.group(1))
    return None


def extract_study_fields(text: str, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    metadata = metadata or {}
    body = text or ""
    fields: dict[str, str] = {
        "study_design": _clean(str(metadata.get("study_design") or "")),
        "population": _clean(str(metadata.get("population") or "")),
        "intervention": _clean(str(metadata.get("intervention") or metadata.get("exposure") or "")),
        "comparator": _clean(str(metadata.get("comparator") or metadata.get("control") or "")),
        "outcomes": _clean(str(metadata.get("outcomes") or metadata.get("primary_outcome") or "")),
        "main_findings": _clean(str(metadata.get("main_findings") or metadata.get("findings") or "")),
        "limitations": _clean(str(metadata.get("limitations") or "")),
    }

    if fields["study_design"] == NOT_REPORTED:
        fields["study_design"] = _labelled(body, "study design|design") or _first((
            r"\b(randomi[sz]ed controlled trial|randomi[sz]ed clinical trial|"
            r"controlled clinical trial|systematic review|meta-analysis|"
            r"prospective cohort study|retrospective cohort study|cohort study|"
            r"case-control study|cross-sectional study|case series|case report)\b",
        ), body) or NOT_REPORTED
    if fields["population"] == NOT_REPORTED:
        fields["population"] = _labelled(body, "population|participants|patients|study participants") or _first((
            r"\b((?:[\w-]+\s+){0,7}(?:patients|participants|subjects|adults|children|infants)"
            r"\s+(?:with|who had|diagnosed with|undergoing)[^.;\n]{0,180})",
            r"\b(included\s+(?:a total of\s+)?\d+[^.;\n]{0,160})",
        ), body) or NOT_REPORTED
    if fields["intervention"] == NOT_REPORTED:
        fields["intervention"] = _labelled(body, "intervention|exposure|treatment") or _first((
            r"\b(?:participants|patients|subjects)\s+(?:were|was)\s+"
            r"(?:randomi[sz]ed to receive|assigned to receive|treated with|given)"
            r"[^.;\n]{1,180}",
            r"\b(received\s+(?:the\s+)?(?:intervention|treatment|placebo|"
            r"[A-Z][\w-]*(?:\s+[A-Z][\w-]*)?)[^.;\n]{0,140})",
        ), body) or NOT_REPORTED
    if fields["comparator"] == NOT_REPORTED:
        fields["comparator"] = _labelled(body, "comparator|control group|control") or _first((
            r"\b(?:compared with|compared to|versus|vs\.?)\s+([^.;\n]{2,160})",
        ), body) or NOT_REPORTED
    if fields["outcomes"] == NOT_REPORTED:
        fields["outcomes"] = _labelled(body, "outcomes?|primary endpoint|primary outcome|endpoints?") or _first((
            r"\bprimary (?:outcome|endpoint)\s+(?:was|is|included)\s+([^.;\n]{2,180})",
        ), body) or NOT_REPORTED
    if fields["main_findings"] == NOT_REPORTED:
        fields["main_findings"] = _labelled(body, "results?|findings|conclusions?") or _first((
            r"\b(we found that[^.;\n]{2,220})",
            r"\b(the results? (?:showed|suggested|indicated)[^.;\n]{2,220})",
        ), body) or NOT_REPORTED
    if fields["limitations"] == NOT_REPORTED:
        fields["limitations"] = _labelled(body, "limitations?|study limitations") or _first((
            r"\b(?:limitations? include|limited by)\s+([^.;\n]{2,180})",
        ), body) or NOT_REPORTED

    return fields


def documents_from_tool_messages(messages: Iterable[Any]) -> list[Any]:
    """Adapt PubMed tool-returned abstracts to the same comparison extractor."""
    documents = []
    for message in messages:
        if getattr(message, "type", "") != "tool" or getattr(message, "name", "") != "pubmed_search":
            continue
        content = getattr(message, "content", "")
        if not isinstance(content, str):
            continue
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            continue
        papers = payload.get("papers", []) if isinstance(payload, dict) else []
        for paper in papers:
            abstract = str(paper.get("abstract") or "").strip()
            title = str(paper.get("title") or "").strip()
            if not abstract or not title:
                continue
            documents.append(SimpleNamespace(
                page_content=abstract,
                metadata={
                    "source_title": title,
                    "url": paper.get("url") or "",
                    "source_type": "pubmed",
                    "publisher": paper.get("journal") or "PubMed",
                    "year": paper.get("publication_date"),
                },
            ))
    return documents


def _source_identity(source: dict[str, Any]) -> tuple[str, str]:
    return (
        str(source.get("title") or "Untitled paper"),
        str(source.get("url") or ""),
    )


def build_comparison_context(
    documents: Iterable[Any], sources: list[dict[str, Any]]
) -> tuple[str, list[dict[str, str]]]:
    """Group retrieved chunks by paper, extract fields, and return a comparison table."""
    source_by_identity: dict[tuple[str, str], str] = {}
    source_by_title: dict[str, str] = {}
    for source in sources:
        identity = _source_identity(source)
        source_id = str(source.get("id") or "")
        source_by_identity.setdefault(identity, source_id)
        source_by_title.setdefault(identity[0], source_id)

    grouped: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
    for document in documents:
        metadata = getattr(document, "metadata", {}) or {}
        title = str(metadata.get("source_title") or metadata.get("filename") or "Untitled paper")
        url = str(metadata.get("url") or "")
        identity = (title, url)
        entry = grouped.setdefault(identity, {"metadata": dict(metadata), "parts": []})
        content = str(getattr(document, "page_content", "") or "").strip()
        if content and content not in entry["parts"]:
            entry["parts"].append(content)

    records = []
    for identity, entry in grouped.items():
        text = "\n\n".join(entry["parts"])
        fields = extract_study_fields(text, entry["metadata"])
        records.append({
            "source_id": source_by_identity.get(identity) or source_by_title.get(identity[0], ""),
            "title": identity[0],
            **fields,
        })

    if len(records) < 2:
        return (
            "Fewer than two distinct source documents were retrieved. "
            "Do not present a comparative conclusion; state that more papers are needed.",
            records,
        )

    columns = (
        ("Paper", "title"), ("Study design", "study_design"),
        ("Population", "population"), ("Intervention / exposure", "intervention"),
        ("Comparator", "comparator"), ("Outcomes", "outcomes"),
        ("Main findings", "main_findings"), ("Limitations", "limitations"),
    )
    header = "| " + " | ".join(label for label, _ in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    rows = []
    for record in records:
        cells = [record[key].replace("|", "\\|") for _, key in columns]
        if record["source_id"]:
            cells[0] += f" [{record['source_id']}]"
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, separator, *rows]), records
