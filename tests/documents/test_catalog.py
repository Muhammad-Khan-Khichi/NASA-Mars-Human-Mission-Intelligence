"""Tests for loading catalog JSONL records."""

import json

from app.documents.catalog import load_catalog


def catalog_record(nasa_id: str, **overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "id": nasa_id,
        "title": "Mars document",
        "source_url": f"https://ntrs.nasa.gov/citations/{nasa_id}",
        "pdf_path": "",
        "sha256": "",
        "download_status": "no_public_pdf_link_found",
    }
    record.update(overrides)
    return record


def write_jsonl(path, *records: object) -> None:
    path.write_text(
        "\n".join(
            item if isinstance(item, str) else json.dumps(item)
            for item in records
        ),
        encoding="utf-8",
    )


def test_load_catalog_normalizes_empty_pdf_fields(tmp_path) -> None:
    catalog_path = tmp_path / "documents.jsonl"
    write_jsonl(catalog_path, catalog_record("20090039983"))

    result = load_catalog(catalog_path)

    assert len(result.records) == 1
    assert result.records[0].entry.nasa_id == "20090039983"
    assert result.records[0].entry.pdf_path is None
    assert result.records[0].entry.sha256 is None
    assert result.issues == ()


def test_load_catalog_reports_bad_rows_and_keeps_valid_rows(tmp_path) -> None:
    catalog_path = tmp_path / "documents.jsonl"
    write_jsonl(
        catalog_path,
        catalog_record("20090039983"),
        "{not json",
        catalog_record("20090039984", pdf_path="data/metadata/secret.pdf"),
    )

    result = load_catalog(catalog_path)

    assert len(result.records) == 1
    assert [(issue.line_number, issue.code) for issue in result.issues] == [
        (2, "invalid_json"),
        (3, "invalid_catalog_record"),
    ]


def test_load_catalog_rejects_duplicate_nasa_ids(tmp_path) -> None:
    catalog_path = tmp_path / "documents.jsonl"
    write_jsonl(
        catalog_path,
        catalog_record("20090039983"),
        catalog_record("20090039983", title="Duplicate"),
    )

    result = load_catalog(catalog_path)

    assert len(result.records) == 1
    assert result.records[0].entry.title == "Mars document"
    assert len(result.issues) == 1
    assert result.issues[0].code == "duplicate_nasa_id"
    assert result.issues[0].nasa_id == "20090039983"
