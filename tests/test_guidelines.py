import json

import pytest

from backend.guidelines import (
    current_guidelines,
    guideline_metadata_for_file,
    load_guideline_catalog,
    resolve_guideline_status,
)


def _write_catalog(path, entries):
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def _entry(guideline_id, filename, **kwargs):
    return {
        "id": guideline_id,
        "filename": filename,
        "title": f"Guideline {guideline_id}",
        "publisher": "Publisher",
        "version": "v1.0",
        "status": "review_required",
        "published_on": None,
        "updated_on": None,
        "last_verified_on": None,
        "supersedes": [],
        "superseded_by": [],
        **kwargs,
    }


def test_catalogue_returns_versioned_metadata_for_exact_filename(tmp_path):
    path = _write_catalog(tmp_path / "catalog.json", [
        _entry(
            "nice-sepsis-v2", "nice_sepsis_v2.pdf", version="NG253 v2",
            status="current", jurisdiction="United Kingdom",
            published_on="2025-11-19", updated_on="2026-02-01",
            last_verified_on="2026-12-15", url="https://example.org/guideline",
        )
    ])
    metadata = guideline_metadata_for_file("nice_sepsis_v2.pdf", path)
    assert metadata["guideline_id"] == "nice-sepsis-v2"
    assert metadata["guideline_version"] == "NG253 v2"
    assert metadata["guideline_status"] == "current"
    assert metadata["published_on"] == "2025-11-19"
    assert metadata["jurisdiction"] == "United Kingdom"
    assert guideline_metadata_for_file("different.pdf", path) == {}


def test_new_current_guideline_supersedes_older_current_version():
    older = _entry("guideline-v1", "guideline-v1.pdf", status="current")
    newer = _entry(
        "guideline-v2", "guideline-v2.pdf", status="current",
        version="v2.0", supersedes=["guideline-v1"],
    )
    entries = [older, newer]
    assert resolve_guideline_status(older, entries) == "superseded"
    assert resolve_guideline_status(newer, entries) == "current"
    assert [item["id"] for item in current_guidelines(entries)] == ["guideline-v2"]


def test_review_required_superseded_and_withdrawn_entries_are_not_current():
    entries = [
        _entry("pending", "pending.pdf", status="review_required"),
        _entry("old", "old.pdf", status="superseded"),
        _entry("withdrawn", "withdrawn.pdf", status="withdrawn"),
        _entry("current", "current.pdf", status="current"),
    ]
    assert [item["id"] for item in current_guidelines(entries)] == ["current"]


def test_catalogue_rejects_duplicate_ids_and_unknown_supersession_targets(tmp_path):
    duplicate = [
        _entry("same", "one.pdf"),
        _entry("same", "two.pdf"),
    ]
    with pytest.raises(ValueError, match="Duplicate guideline id"):
        load_guideline_catalog(_write_catalog(tmp_path / "duplicate.json", duplicate))

    bad_reference = [
        _entry("one", "one.pdf", supersedes=["missing"]),
    ]
    with pytest.raises(ValueError, match="Unknown supersedes"):
        load_guideline_catalog(_write_catalog(tmp_path / "bad-reference.json", bad_reference))


def test_catalogue_rejects_path_traversal_filenames(tmp_path):
    entries = [_entry("unsafe", "../outside.pdf")]
    with pytest.raises(ValueError, match="basename"):
        load_guideline_catalog(_write_catalog(tmp_path / "unsafe.json", entries))



def test_catalogue_requires_verified_date_for_current_entries(tmp_path):
    entries = [_entry("current", "current.pdf", status="current")]
    with pytest.raises(ValueError, match="requires last_verified_on"):
        load_guideline_catalog(_write_catalog(tmp_path / "unverified.json", entries))


def test_catalogue_rejects_invalid_dates_and_supersession_cycles(tmp_path):
    invalid_date = [
        _entry("bad-date", "bad-date.pdf", published_on="31-12-2026"),
    ]
    with pytest.raises(ValueError, match="ISO YYYY-MM-DD"):
        load_guideline_catalog(_write_catalog(tmp_path / "bad-date.json", invalid_date))

    cycle = [
        _entry("one", "one.pdf", supersedes=["two"]),
        _entry("two", "two.pdf", supersedes=["one"]),
    ]
    with pytest.raises(ValueError, match="supersession cycle"):
        load_guideline_catalog(_write_catalog(tmp_path / "cycle.json", cycle))
