"""Tests for processed document and chunk record schemas."""

import pytest
from pydantic import ValidationError

from app.documents.schemas import (
    ChunkRecord,
    DocumentRecord,
    ProcessingError,
    ProcessingInfo,
    ProcessingStatus,
    SourcePdf,
)

VALID_SHA256 = "a" * 64


def make_document(**overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "document_id": "ntrs:20240015571",
        "source": {
            "nasa_id": "20240015571",
            "citation_url": "https://ntrs.nasa.gov/citations/20240015571",
        },
        "source_pdf": {
            "relative_path": (
                "data/pdfs/01_mission_architecture/example.pdf"
            ),
            "sha256": VALID_SHA256,
        },
    }
    document.update(overrides)
    return document


def test_document_record_validates_identity_and_jsonl_serialization() -> None:
    record = DocumentRecord.model_validate(make_document())

    assert record.document_id == "ntrs:20240015571"
    assert record.model_dump(mode="json")["schema_version"] == "1.0"
    assert record.model_dump(mode="json")["source"]["nasa_id"] == "20240015571"


def test_document_record_rejects_mismatched_nasa_id() -> None:
    with pytest.raises(ValidationError, match="must match the NASA ID"):
        DocumentRecord.model_validate(make_document(document_id="ntrs:20240015572"))


def test_skipped_no_pdf_record_cannot_reference_a_pdf() -> None:
    processing = ProcessingInfo(status=ProcessingStatus.SKIPPED_NO_PDF)

    with pytest.raises(ValidationError, match="must not include source_pdf"):
        DocumentRecord.model_validate(
            make_document(processing=processing.model_dump())
        )


def test_failed_record_requires_an_individual_error() -> None:
    with pytest.raises(ValidationError, match="must include an error"):
        DocumentRecord.model_validate(
            make_document(
                source_pdf=None,
                processing={"status": ProcessingStatus.FAILED},
            )
        )


def test_revision_verification_flag_is_preserved() -> None:
    record = DocumentRecord.model_validate(
        make_document(
            document_id="ntrs:20250010956",
            source={
                "nasa_id": "20250010956",
                "citation_url": "https://ntrs.nasa.gov/citations/20250010956",
            },
            processing={
                "review_flags": ["revision_verification_required"],
            },
        )
    )

    assert record.processing.review_flags == ["revision_verification_required"]


def test_source_pdf_rejects_paths_outside_the_pdf_directory() -> None:
    with pytest.raises(ValidationError, match="must stay within data/pdfs"):
        SourcePdf(relative_path="data/metadata/documents.jsonl", sha256=VALID_SHA256)

    with pytest.raises(ValidationError, match="must stay within data/pdfs"):
        SourcePdf(relative_path="data/pdfs/../../outside.pdf", sha256=VALID_SHA256)


def test_chunk_record_validates_page_bounds_and_character_count() -> None:
    chunk = {
        "chunk_id": f"sha256:{'b' * 64}",
        "document_id": "ntrs:20240015571",
        "source_pdf_sha256": VALID_SHA256,
        "chunker_version": "page-section-v1",
        "ordinal": 0,
        "text": "Mars mission.",
        "page_start": 3,
        "page_end": 4,
        "character_count": len("Mars mission."),
    }

    assert ChunkRecord.model_validate(chunk).page_start == 3

    with pytest.raises(ValidationError, match="page_end"):
        ChunkRecord.model_validate({**chunk, "page_end": 2})

    with pytest.raises(ValidationError, match="character_count"):
        ChunkRecord.model_validate({**chunk, "character_count": 1})


def test_failed_document_can_retain_stage_and_error_code() -> None:
    record = DocumentRecord.model_validate(
        make_document(
            source_pdf=None,
            processing={
                "status": ProcessingStatus.FAILED,
                "error": ProcessingError(
                    stage="catalog",
                    code="invalid_record",
                    message="The catalog record could not be normalized.",
                ).model_dump(),
            },
        )
    )

    assert record.processing.error is not None
    assert record.processing.error.stage == "catalog"
