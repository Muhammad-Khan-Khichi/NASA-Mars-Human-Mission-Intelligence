"""PDF validation and page-by-page text extraction."""

import hashlib
import hmac
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.documents.discovery import DiscoveryResult, DiscoveryStatus
from app.documents.schemas import ProcessingError, ProcessingStatus

_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")
_PDF_HEADER_SEARCH_BYTES = 1024
_HASH_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class ExtractedPage:
    """Uncleaned text extracted from one one-based PDF page."""

    page_number: int
    text: str


@dataclass(frozen=True)
class PdfMetadata:
    """Selected raw metadata values reported by the PDF file."""

    title: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: str | None = None
    creator: str | None = None
    producer: str | None = None
    creation_date: str | None = None
    modification_date: str | None = None


@dataclass(frozen=True)
class PdfExtractionResult:
    """Extraction output or an explicit per-document outcome."""

    document_id: str
    status: ProcessingStatus
    source_pdf_sha256: str | None = None
    pages: tuple[ExtractedPage, ...] = ()
    metadata: PdfMetadata = PdfMetadata()
    warnings: tuple[str, ...] = ()
    review_flags: tuple[str, ...] = ()
    error: ProcessingError | None = None

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def text_char_count(self) -> int:
        return sum(len(page.text) for page in self.pages)


def extract_document_pdf(discovery: DiscoveryResult) -> PdfExtractionResult:
    """Validate a discovered PDF, verify its catalog checksum, and extract text."""

    document_id = f"ntrs:{discovery.record.entry.nasa_id}"
    if discovery.status == DiscoveryStatus.SKIPPED_NO_PDF:
        return PdfExtractionResult(
            document_id=document_id,
            status=ProcessingStatus.SKIPPED_NO_PDF,
            warnings=discovery.warnings,
            review_flags=discovery.review_flags,
        )
    if discovery.status == DiscoveryStatus.FAILED:
        return PdfExtractionResult(
            document_id=document_id,
            status=ProcessingStatus.FAILED,
            warnings=discovery.warnings,
            review_flags=discovery.review_flags,
            error=discovery.error
            or ProcessingError(
                stage="discovery",
                code="unknown_discovery_failure",
                message="Document discovery failed without a specific error.",
            ),
        )

    entry = discovery.record.entry
    pdf_path = discovery.pdf_path
    if pdf_path is None:
        return _failure(
            document_id,
            discovery,
            "missing_discovered_path",
            "Discovery marked the PDF available but provided no local path.",
        )

    expected_sha256 = entry.sha256
    if expected_sha256 is None:
        return _failure(
            document_id,
            discovery,
            "catalog_checksum_missing",
            "Catalog has no SHA-256 checksum; PDF was not opened.",
        )
    if _SHA256_PATTERN.fullmatch(expected_sha256) is None:
        return _failure(
            document_id,
            discovery,
            "invalid_catalog_checksum",
            "Catalog SHA-256 must contain exactly 64 lowercase hexadecimal characters.",
        )

    try:
        if not pdf_path.is_file():
            return _failure(
                document_id,
                discovery,
                "pdf_missing",
                "Discovered PDF is no longer a readable file.",
            )
        if pdf_path.stat().st_size == 0:
            return _failure(
                document_id,
                discovery,
                "empty_pdf",
                "PDF file is empty.",
            )

        with pdf_path.open("rb") as pdf_file:
            header = pdf_file.read(_PDF_HEADER_SEARCH_BYTES)
        if b"%PDF-" not in header:
            return _failure(
                document_id,
                discovery,
                "invalid_pdf_signature",
                "File does not contain a PDF header in its first 1024 bytes.",
            )

        actual_sha256 = _calculate_sha256(pdf_path)
    except OSError as error:
        return _failure(
            document_id,
            discovery,
            "pdf_io_error",
            f"Unable to read PDF file: {error}",
        )

    if not hmac.compare_digest(expected_sha256, actual_sha256):
        return PdfExtractionResult(
            document_id=document_id,
            status=ProcessingStatus.CHECKSUM_MISMATCH,
            source_pdf_sha256=actual_sha256,
            warnings=discovery.warnings,
            review_flags=discovery.review_flags,
            error=ProcessingError(
                stage="validation",
                code="checksum_mismatch",
                message=(
                    f"Catalog checksum {expected_sha256} does not match "
                    f"the file checksum {actual_sha256}; PDF was not opened."
                ),
            ),
        )

    try:
        with pymupdf.open(pdf_path) as document:
            if document.needs_pass:
                return _failure(
                    document_id,
                    discovery,
                    "password_protected_pdf",
                    "PDF requires a password; protected content was not extracted.",
                    actual_sha256,
                )

            pages = tuple(
                ExtractedPage(
                    page_number=page_number,
                    text=page.get_text("text", sort=True),
                )
                for page_number, page in enumerate(document, start=1)
            )
            metadata = _read_pdf_metadata(document.metadata)
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, OSError) as error:
        return _failure(
            document_id,
            discovery,
            "pdf_parse_error",
            f"PyMuPDF could not read the PDF: {error}",
            actual_sha256,
        )

    warnings = list(discovery.warnings)
    warnings.extend(
        f"page_{page.page_number}_no_extractable_text"
        for page in pages
        if not page.text.strip()
    )
    status = (
        ProcessingStatus.PROCESSED_WITH_WARNINGS
        if warnings
        else ProcessingStatus.PROCESSED
    )
    return PdfExtractionResult(
        document_id=document_id,
        status=status,
        source_pdf_sha256=actual_sha256,
        pages=pages,
        metadata=metadata,
        warnings=tuple(warnings),
        review_flags=discovery.review_flags,
    )


def _calculate_sha256(pdf_path: Path) -> str:
    digest = hashlib.sha256()
    with pdf_path.open("rb") as pdf_file:
        for block in iter(lambda: pdf_file.read(_HASH_CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_pdf_metadata(raw_metadata: dict[str, object] | None) -> PdfMetadata:
    metadata = raw_metadata or {}

    def get_text(key: str) -> str | None:
        value = metadata.get(key)
        return value if isinstance(value, str) and value else None

    return PdfMetadata(
        title=get_text("title"),
        author=get_text("author"),
        subject=get_text("subject"),
        keywords=get_text("keywords"),
        creator=get_text("creator"),
        producer=get_text("producer"),
        creation_date=get_text("creationDate"),
        modification_date=get_text("modDate"),
    )


def _failure(
    document_id: str,
    discovery: DiscoveryResult,
    code: str,
    message: str,
    source_pdf_sha256: str | None = None,
) -> PdfExtractionResult:
    return PdfExtractionResult(
        document_id=document_id,
        status=ProcessingStatus.FAILED,
        source_pdf_sha256=source_pdf_sha256,
        warnings=discovery.warnings,
        review_flags=discovery.review_flags,
        error=ProcessingError(stage="pdf_extraction", code=code, message=message),
    )
