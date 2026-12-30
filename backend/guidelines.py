"""Curated guideline catalogue validation, versioning and supersession resolution."""
from __future__ import annotations

import json
from datetime import date
import os
from pathlib import Path
from typing import Any

DEFAULT_CATALOG = Path("guidelines/catalog.json")
VALID_STATUSES = {"current", "superseded", "withdrawn", "review_required", "draft"}


def load_guideline_catalog(path: str | Path | None = None) -> list[dict[str, Any]]:
    catalog_path = Path(path or os.getenv("GUIDELINE_CATALOG_PATH", str(DEFAULT_CATALOG)))
    try:
        entries = json.loads(catalog_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read guideline catalogue: {catalog_path}") from exc
    if not isinstance(entries, list):
        raise ValueError("Guideline catalogue must be a JSON array")

    seen_ids: set[str] = set()
    seen_files: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Guideline entry {index} must be an object")
        for required in ("id", "filename", "title", "publisher", "version", "status"):
            if not str(entry.get(required) or "").strip():
                raise ValueError(f"Guideline entry {index} is missing {required}")
        guideline_id = str(entry["id"]).strip()
        filename = Path(str(entry["filename"])).name.casefold()
        if guideline_id in seen_ids:
            raise ValueError(f"Duplicate guideline id: {guideline_id}")
        if filename in seen_files:
            raise ValueError(f"Duplicate guideline filename: {filename}")
        if entry["status"] not in VALID_STATUSES:
            raise ValueError(f"Invalid status for {guideline_id}: {entry['status']}")
        for date_field in ("published_on", "updated_on", "last_verified_on"):
            value = entry.get(date_field)
            if value:
                try:
                    date.fromisoformat(str(value))
                except ValueError as exc:
                    raise ValueError(f"{date_field} must be ISO YYYY-MM-DD for {guideline_id}") from exc
        if entry["status"] == "current" and not entry.get("last_verified_on"):
            raise ValueError(f"Current guideline {guideline_id} requires last_verified_on")
        if Path(str(entry["filename"])).name != str(entry["filename"]):
            raise ValueError(f"Guideline filename must be a basename: {entry['filename']}")
        seen_ids.add(guideline_id)
        seen_files.add(filename)

    id_set = {str(entry["id"]) for entry in entries}
    for entry in entries:
        for relation in ("supersedes", "superseded_by"):
            values = entry.get(relation) or []
            if isinstance(values, str):
                values = [values]
            if not isinstance(values, list):
                raise ValueError(f"{relation} must be a list for {entry['id']}")
            unknown = set(map(str, values)) - id_set
            if unknown:
                raise ValueError(f"Unknown {relation} references for {entry['id']}: {sorted(unknown)}")
            if entry["id"] in values:
                raise ValueError(f"Guideline {entry['id']} cannot reference itself in {relation}")
    graph = {str(entry["id"]): [] for entry in entries}
    for entry in entries:
        values = entry.get("supersedes") or []
        values = [values] if isinstance(values, str) else values
        graph[str(entry["id"])].extend(str(value) for value in values)
        replaced_by = entry.get("superseded_by") or []
        replaced_by = [replaced_by] if isinstance(replaced_by, str) else replaced_by
        for successor_id in replaced_by:
            # A.superseded_by = B is equivalent to B.supersedes = A.
            graph[str(successor_id)].append(str(entry["id"]))

    def visit(node: str, active: set[str], completed: set[str]) -> None:
        if node in active:
            raise ValueError(f"Guideline supersession cycle includes {node}")
        if node in completed:
            return
        active.add(node)
        for predecessor in graph.get(node, []):
            visit(predecessor, active, completed)
        active.remove(node)
        completed.add(node)

    completed: set[str] = set()
    for guideline_id in graph:
        visit(guideline_id, set(), completed)
    return entries


def resolve_guideline_status(
    entry: dict[str, Any], entries: list[dict[str, Any]]
) -> str:
    """Resolve stale 'current' labels when a newer current entry supersedes this one."""
    status = str(entry.get("status") or "review_required")
    if status != "current":
        return status
    guideline_id = str(entry.get("id") or "")
    by_id = {str(item.get("id")): item for item in entries}
    superseded_by = entry.get("superseded_by") or []
    if isinstance(superseded_by, str):
        superseded_by = [superseded_by]
    for successor_id in superseded_by:
        successor = by_id.get(str(successor_id))
        if successor and successor.get("status") != "withdrawn":
            return "superseded"
    for candidate in entries:
        supersedes = candidate.get("supersedes") or []
        if isinstance(supersedes, str):
            supersedes = [supersedes]
        if guideline_id in supersedes and candidate.get("status") != "withdrawn":
            return "superseded"
    return "current"


def guideline_metadata_for_file(
    filename: str, path: str | Path | None = None
) -> dict[str, Any]:
    entries = load_guideline_catalog(path)
    target = Path(filename).name.casefold()
    for entry in entries:
        if Path(str(entry["filename"])).name.casefold() != target:
            continue
        status = resolve_guideline_status(entry, entries)
        superseded_by = entry.get("superseded_by") or []
        if isinstance(superseded_by, str):
            superseded_by = [superseded_by]
        metadata = {
            "category": "medical_guideline",
            "source_type": "clinical_guideline",
            "source_title": entry["title"],
            "publisher": entry["publisher"],
            "year": entry.get("year"),
            "url": entry.get("url", ""),
            "guideline_id": entry["id"],
            "guideline_version": entry["version"],
            "guideline_status": status,
            "published_on": entry.get("published_on"),
            "updated_on": entry.get("updated_on"),
            "last_verified_on": entry.get("last_verified_on"),
            "jurisdiction": entry.get("jurisdiction", ""),
            "superseded_by": ",".join(map(str, superseded_by)),
        }
        # Chroma metadata values must be JSON scalar values; omit unknown dates
        # rather than attempting to persist Python None.
        return {key: value for key, value in metadata.items() if value is not None and value != ""}
    return {}


def current_guidelines(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only explicitly current, non-superseded catalogue entries."""
    return [
        entry for entry in entries
        if resolve_guideline_status(entry, entries) == "current"
    ]
