"""JSONL record schemas for processed NASA documents and chunks."""

from datetime import date, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

Sha256Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
NasaDocumentId = Annotated[str, Field(pattern=r"^\d{11}$")]
DocumentIdentifier = Annotated[str, Field(pattern=r"^ntrs:\d{11}$")]


class StrictModel(BaseModel):
    """Base model that rejects fields outside the declared JSONL schema."""

    model_config = ConfigDict(extra="forbid")


class DocumentSource(StrictModel):
    """NASA catalog identity and citation for a document."""

    system: Literal["ntrs"] = "ntrs"
    nasa_id: NasaDocumentId
    citation_url: AnyHttpUrl


class CenterMetadata(StrictModel):
    """Normalized NASA center information."""

    code: str | None = None
    name: str | None = None


class DocumentMetadata(StrictModel):
    """Catalog metadata normalized for processing output."""

    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    publication_date: date | None = None
    abstract: str | None = None
    report_number: str | None = None
    document_type: str | None = None
    center: CenterMetadata | None = None
    subject_categories: list[str] = Field(default_factory=list)
    topic_folder: str | None = None


class SourcePdf(StrictModel):
    """Reference and catalog checksum for an unchanged source PDF."""

    relative_path: str
    sha256: Sha256Digest

    @model_validator(mode="after")
    def validate_relative_pdf_path(self) -> "SourcePdf":
        path = PurePosixPath(self.relative_path)
        if (
            "\\" in self.relative_path
            or path.is_absolute()
            or not self.relative_path.startswith("data/pdfs/")
            or any(part in {"", ".", ".."} for part in path.parts)
        ):
            raise ValueError("relative_path must stay within data/pdfs")
        if path.suffix.lower() != ".pdf":
            raise ValueError("relative_path must point to a PDF")
        return self


class ProcessingStatus(StrEnum):
    """Final or pending outcome for processing one catalog record."""

    PENDING = "pending"
    PROCESSED = "processed"
    PROCESSED_WITH_WARNINGS = "processed_with_warnings"
    SKIPPED_NO_PDF = "skipped_no_pdf"
    FAILED = "failed"
    CHECKSUM_MISMATCH = "checksum_mismatch"


class ProcessingError(StrictModel):
    """A failure tied to the pipeline stage that produced it."""

    stage: str = Field(min_length=1)
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ProcessingInfo(StrictModel):
    """Extraction outcome and diagnostics for one document."""

    status: ProcessingStatus = ProcessingStatus.PENDING
    extractor: str | None = None
    extractor_version: str | None = None
    processed_at: datetime | None = None
    page_count: int | None = Field(default=None, ge=0)
    text_char_count: int | None = Field(default=None, ge=0)
    warnings: list[str] = Field(default_factory=list)
    review_flags: list[str] = Field(default_factory=list)
    error: ProcessingError | None = None


class DocumentRecord(StrictModel):
    """One JSONL row describing a catalog document and its processing result."""

    schema_version: Literal["1.0"] = "1.0"
    document_id: DocumentIdentifier
    source: DocumentSource
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    source_pdf: SourcePdf | None = None
    processing: ProcessingInfo = Field(default_factory=ProcessingInfo)
    chunk_count: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_document_identity_and_status(self) -> "DocumentRecord":
        expected_id = f"ntrs:{self.source.nasa_id}"
        if self.document_id != expected_id:
            raise ValueError("document_id must match the NASA ID in source")
        if (
            self.processing.status == ProcessingStatus.SKIPPED_NO_PDF
            and self.source_pdf is not None
        ):
            raise ValueError("skipped_no_pdf records must not include source_pdf")
        if (
            self.processing.status == ProcessingStatus.CHECKSUM_MISMATCH
            and self.processing.error is None
        ):
            raise ValueError("checksum_mismatch records must include an error")
        if (
            self.processing.status == ProcessingStatus.FAILED
            and self.processing.error is None
        ):
            raise ValueError("failed records must include an error")
        return self


class ChunkRecord(StrictModel):
    """One JSONL row containing text and source-page references for a chunk."""

    schema_version: Literal["1.0"] = "1.0"
    chunk_id: Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
    document_id: DocumentIdentifier
    source_pdf_sha256: Sha256Digest
    chunker_version: str = Field(min_length=1)
    ordinal: int = Field(ge=0)
    text: str = Field(min_length=1)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    section_heading: str | None = None
    character_count: int = Field(ge=1)
    token_count: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_chunk_bounds_and_length(self) -> "ChunkRecord":
        if self.page_end < self.page_start:
            raise ValueError("page_end must be greater than or equal to page_start")
        if self.character_count != len(self.text):
            raise ValueError("character_count must match the length of text")
        return self
