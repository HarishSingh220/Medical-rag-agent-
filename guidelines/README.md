# Curated guideline sources and lifecycle management

This catalogue is an allow-list, not a bundle of third-party PDFs. Obtain each
document from the publisher's official page and check its licence before storing
it locally. Save the PDF under `medical_data/` using the exact filename in
`catalog.json`, then run `python -m backend.process_medical_data`.

## Version fields

Each catalogue entry records:
- `version`: publisher version, recommendation identifier or dated snapshot label.
- `published_on`, `updated_on`, `last_verified_on`: ISO dates where known.
- `jurisdiction`: intended country or region.
- `status`: `current`, `superseded`, `withdrawn`, `review_required` or `draft`.
- `supersedes` and `superseded_by`: catalogue IDs defining explicit replacement links.

The starter entries intentionally use `review_required`. Verify the publisher's
latest document, publication/update dates, jurisdiction and licence before changing
an entry to `current`. Do not set `current` merely because a PDF is present.

When a new version replaces an older one, add a new catalogue entry with a new ID,
record the old ID in its `supersedes` list, and set the old entry's status to
`superseded` (and its `superseded_by` list to the new ID). The resolver also
detects a current entry that lists an older entry in `supersedes`, so a stale
`current` label on the older version will not make it retrievable.

Only documents resolved as `current` are eligible for guideline-only retrieval.
After changing the catalogue, rebuild the trusted corpus so the version and
lifecycle metadata is copied into the Chroma index. The app can report a catalogue
version and its status, but the user must still check for publisher updates and
jurisdiction-specific applicability. This is a research aid, not clinical advice.
