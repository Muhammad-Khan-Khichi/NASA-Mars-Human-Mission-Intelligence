"""Tests for PDF validation and PyMuPDF extraction."""

import hashlib
import json

import pymupdf

from app.documents.catalog import load_catalog
from app.documents.discovery import discover_documents
from app.documents.pdf_reader import extract_document_pdf
from app.documents.schemas import ProcessingStatus


def _make_pdf(path, pages: tuple[str, ...]) -> None:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def _make_discovery(
    tmp_path,
    nasa_id: str,
    pdf_path: str,
    *,
    pdf_bytes: bytes | None = None,
    expected_sha256: str | None = None,
    download_status: str = "downloaded",
):
    absolute_pdf_path = tmp_path.joinpath(*pdf_path.split("/"))
    absolute_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_bytes is not None:
        absolute_pdf_path.write_bytes(pdf_bytes)

    if expected_sha256 is None and absolute_pdf_path.is_file():
        expected_sha256 = hashlib.sha256(absolute_pdf_path.read_bytes()).hexdigest()

    record = {
        "id": nasa_id,
        "source_url": f"https://ntrs.nasa.gov/citations/{nasa_id}",
        "pdf_path": pdf_path,
        "sha256": expected_sha256 or "",
        "download_status": download_status,
    }
    catalog_path = tmp_path / "documents.jsonl"
    catalog_path.write_text(json.dumps(record), encoding="utf-8")
    loaded = load_catalog(catalog_path)
    assert not loaded.issues
    return discover_documents(loaded.records, tmp_path)[0]


def test_extract_pdf_returns_page_text_and_metadata(tmp_path) -> None:
    relative_path = "data/pdfs/01_topic/sample.pdf"
    pdf_path = tmp_path.joinpath(*relative_path.split("/"))
    pdf_path.parent.mkdir(parents=True)
    _make_pdf(pdf_path, ("Mars mission requirements", "Crew health systems"))
    discovery = _make_discovery(
        tmp_path,
        "20090010571",
        relative_path,
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.PROCESSED
    assert result.document_id == "ntrs:20090010571"
    assert result.page_count == 2
    assert "Mars mission requirements" in result.pages[0].text
    assert "Crew health systems" in result.pages[1].text
    assert result.text_char_count > 0
    assert result.source_pdf_sha256 == discovery.record.entry.sha256


def test_checksum_mismatch_stops_before_pdf_parsing(tmp_path) -> None:
    relative_path = "data/pdfs/01_topic/sample.pdf"
    pdf_path = tmp_path.joinpath(*relative_path.split("/"))
    pdf_path.parent.mkdir(parents=True)
    _make_pdf(pdf_path, ("Mars mission",))
    discovery = _make_discovery(
        tmp_path,
        "20090010571",
        relative_path,
        expected_sha256="0" * 64,
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.CHECKSUM_MISMATCH
    assert result.error is not None
    assert result.error.code == "checksum_mismatch"
    assert result.pages == ()


def test_missing_catalog_checksum_is_an_explicit_failure(tmp_path) -> None:
    relative_path = "data/pdfs/01_topic/sample.pdf"
    pdf_path = tmp_path.joinpath(*relative_path.split("/"))
    pdf_path.parent.mkdir(parents=True)
    _make_pdf(pdf_path, ("Mars mission",))
    discovery = _make_discovery(
        tmp_path,
        "20090010571",
        relative_path,
        expected_sha256="",
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.FAILED
    assert result.error is not None
    assert result.error.code == "catalog_checksum_missing"


def test_invalid_pdf_signature_is_rejected(tmp_path) -> None:
    relative_path = "data/pdfs/01_topic/not-a-pdf.pdf"
    data = b"not a PDF"
    discovery = _make_discovery(
        tmp_path,
        "20090010571",
        relative_path,
        pdf_bytes=data,
        expected_sha256=hashlib.sha256(data).hexdigest(),
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.FAILED
    assert result.error is not None
    assert result.error.code == "invalid_pdf_signature"


def test_pages_without_text_are_reported_as_warnings(tmp_path) -> None:
    relative_path = "data/pdfs/01_topic/blank-page.pdf"
    pdf_path = tmp_path.joinpath(*relative_path.split("/"))
    pdf_path.parent.mkdir(parents=True)
    _make_pdf(pdf_path, ("Text page", ""))
    discovery = _make_discovery(
        tmp_path,
        "20090010571",
        relative_path,
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.PROCESSED_WITH_WARNINGS
    assert result.warnings == ("page_2_no_extractable_text",)


def test_catalog_only_document_remains_skipped(tmp_path) -> None:
    discovery = _make_discovery(
        tmp_path,
        "20090039983",
        "",
        download_status="no_public_pdf_link_found",
    )

    result = extract_document_pdf(discovery)

    assert result.status == ProcessingStatus.SKIPPED_NO_PDF
    assert result.pages == ()
