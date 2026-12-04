"""Tests for safe local PDF discovery."""

import json

from app.documents.catalog import load_catalog
from app.documents.discovery import DiscoveryStatus, discover_documents


def catalog_record(
    nasa_id: str,
    pdf_path: str,
    download_status: str = "downloaded",
) -> dict[str, str]:
    return {
        "id": nasa_id,
        "source_url": f"https://ntrs.nasa.gov/citations/{nasa_id}",
        "pdf_path": pdf_path,
        "sha256": "a" * 64,
        "download_status": download_status,
    }


def load_records(tmp_path, *records: dict[str, str]):
    catalog_path = tmp_path / "documents.jsonl"
    catalog_path.write_text(
        "\n".join(json.dumps(record) for record in records),
        encoding="utf-8",
    )
    return load_catalog(catalog_path).records


def test_discovery_finds_local_pdf_without_reading_its_contents(tmp_path) -> None:
    pdf_path = tmp_path / "data" / "pdfs" / "01_topic" / "sample.pdf"
    pdf_path.parent.mkdir(parents=True)
    pdf_path.write_bytes(b"placeholder for discovery-only test")
    records = load_records(
        tmp_path,
        catalog_record("20090010571", "data/pdfs/01_topic/sample.pdf"),
    )

    results = discover_documents(records, tmp_path)

    assert len(results) == 1
    assert results[0].status == DiscoveryStatus.AVAILABLE
    assert results[0].pdf_path == pdf_path.resolve()
    assert results[0].error is None


def test_catalog_record_without_pdf_is_skipped(tmp_path) -> None:
    records = load_records(
        tmp_path,
        catalog_record(
            "20090039983",
            "",
            download_status="no_public_pdf_link_found",
        ),
    )

    result = discover_documents(records, tmp_path)[0]

    assert result.status == DiscoveryStatus.SKIPPED_NO_PDF
    assert result.pdf_path is None
    assert result.error is None


def test_catalog_path_that_does_not_exist_is_a_recorded_failure(tmp_path) -> None:
    records = load_records(
        tmp_path,
        catalog_record("20090010571", "data/pdfs/01_topic/missing.pdf"),
    )

    result = discover_documents(records, tmp_path)[0]

    assert result.status == DiscoveryStatus.FAILED
    assert result.error is not None
    assert result.error.code == "pdf_missing"


def test_stale_catalog_path_uses_one_exact_id_match_with_warning(tmp_path) -> None:
    pdf_path = tmp_path / "data" / "pdfs" / "01_topic" / "20090010571_actual.pdf"
    pdf_path.parent.mkdir(parents=True)
    pdf_path.write_bytes(b"placeholder for discovery-only test")
    records = load_records(
        tmp_path,
        catalog_record(
            "20090010571",
            "data/pdfs/01_topic/20090010571_truncated",
        ),
    )

    result = discover_documents(records, tmp_path)[0]

    assert result.status == DiscoveryStatus.AVAILABLE
    assert result.pdf_path == pdf_path.resolve()
    assert len(result.warnings) == 1
    assert "Verify its catalog checksum" in result.warnings[0]


def test_ambiguous_id_matches_are_not_selected(tmp_path) -> None:
    pdf_directory = tmp_path / "data" / "pdfs" / "01_topic"
    pdf_directory.mkdir(parents=True)
    (pdf_directory / "20090010571_first.pdf").write_bytes(b"first")
    (pdf_directory / "20090010571_second.pdf").write_bytes(b"second")
    records = load_records(
        tmp_path,
        catalog_record(
            "20090010571",
            "data/pdfs/01_topic/20090010571_missing.pdf",
        ),
    )

    result = discover_documents(records, tmp_path)[0]

    assert result.status == DiscoveryStatus.FAILED
    assert result.error is not None
    assert result.error.code == "ambiguous_pdf_match"


def test_revision_document_is_flagged_during_discovery(tmp_path) -> None:
    pdf_path = tmp_path / "data" / "pdfs" / "01_topic" / "revision.pdf"
    pdf_path.parent.mkdir(parents=True)
    pdf_path.write_bytes(b"placeholder for discovery-only test")
    records = load_records(
        tmp_path,
        catalog_record("20250010956", "data/pdfs/01_topic/revision.pdf"),
    )

    result = discover_documents(records, tmp_path)[0]

    assert "revision_verification_required" in result.review_flags
