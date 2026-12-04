"""Safe mapping of validated catalog records to local PDF paths."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from collections.abc import Iterable

from app.documents.catalog import LoadedCatalogRecord
from app.documents.schemas import ProcessingError

REVISION_REVIEW_NASA_ID = "20250010956"


class DiscoveryStatus(StrEnum):
    """Outcome of checking a catalog record for a local PDF."""

    AVAILABLE = "available"
    SKIPPED_NO_PDF = "skipped_no_pdf"
    FAILED = "failed"


@dataclass(frozen=True)
class DiscoveryResult:
    """A catalog record with a safe local path or an explicit outcome."""

    record: LoadedCatalogRecord
    status: DiscoveryStatus
    pdf_path: Path | None = None
    warnings: tuple[str, ...] = ()
    review_flags: tuple[str, ...] = ()
    error: ProcessingError | None = None


def discover_documents(
    records: Iterable[LoadedCatalogRecord],
    project_root: Path,
) -> tuple[DiscoveryResult, ...]:
    """Check catalog paths without opening PDFs or modifying source data."""

    resolved_project_root = project_root.resolve()
    pdf_root = (resolved_project_root / "data" / "pdfs").resolve()
    results: list[DiscoveryResult] = []

    for record in records:
        entry = record.entry
        review_flags = (
            ("revision_verification_required",)
            if entry.nasa_id == REVISION_REVIEW_NASA_ID
            else ()
        )

        if entry.pdf_path is None:
            warnings = ()
            if entry.download_status == "downloaded":
                warnings = (
                    "Catalog says downloaded but provides no pdf_path.",
                )
            results.append(
                DiscoveryResult(
                    record=record,
                    status=DiscoveryStatus.SKIPPED_NO_PDF,
                    warnings=warnings,
                    review_flags=review_flags,
                )
            )
            continue

        if entry.download_status != "downloaded":
            results.append(
                DiscoveryResult(
                    record=record,
                    status=DiscoveryStatus.FAILED,
                    review_flags=review_flags,
                    error=ProcessingError(
                        stage="discovery",
                        code="catalog_status_conflict",
                        message=(
                            "Catalog provides a PDF path but download_status "
                            f"is {entry.download_status!r}, not 'downloaded'."
                        ),
                    ),
                )
            )
            continue

        relative_path = PurePosixPath(entry.pdf_path)
        candidate_path = resolved_project_root.joinpath(*relative_path.parts)
        resolved_path = candidate_path.resolve()

        try:
            resolved_path.relative_to(pdf_root)
        except ValueError:
            results.append(
                DiscoveryResult(
                    record=record,
                    status=DiscoveryStatus.FAILED,
                    review_flags=review_flags,
                    error=ProcessingError(
                        stage="discovery",
                        code="unsafe_pdf_path",
                        message="Resolved PDF path is outside data/pdfs.",
                    ),
                )
            )
            continue

        if resolved_path.exists() and not resolved_path.is_file():
            results.append(
                DiscoveryResult(
                    record=record,
                    status=DiscoveryStatus.FAILED,
                    review_flags=review_flags,
                    error=ProcessingError(
                        stage="discovery",
                        code="pdf_path_not_file",
                        message=f"Catalog PDF path is not a file: {entry.pdf_path}",
                    ),
                )
            )
            continue

        if resolved_path.is_file() and resolved_path.suffix.lower() != ".pdf":
            results.append(
                DiscoveryResult(
                    record=record,
                    status=DiscoveryStatus.FAILED,
                    review_flags=review_flags,
                    error=ProcessingError(
                        stage="discovery",
                        code="invalid_pdf_extension",
                        message="Catalog path exists but does not have a .pdf extension.",
                    ),
                )
            )
            continue

        warnings: tuple[str, ...] = ()
        if not resolved_path.is_file():
            matches = sorted(
                path.resolve()
                for path in pdf_root.rglob(f"{entry.nasa_id}_*.pdf")
                if path.is_file()
            )
            safe_matches: list[Path] = []
            for match in matches:
                try:
                    match.relative_to(pdf_root)
                except ValueError:
                    continue
                safe_matches.append(match)

            if len(safe_matches) != 1:
                code = "pdf_missing" if not safe_matches else "ambiguous_pdf_match"
                message = (
                    "No local PDF matches this NASA ID."
                    if not safe_matches
                    else "Multiple local PDFs match this NASA ID; refusing to choose."
                )
                results.append(
                    DiscoveryResult(
                        record=record,
                        status=DiscoveryStatus.FAILED,
                        review_flags=review_flags,
                        error=ProcessingError(
                            stage="discovery",
                            code=code,
                            message=message,
                        ),
                    )
                )
                continue

            resolved_path = safe_matches[0]
            warnings = (
                "Catalog PDF path was unavailable; a unique file with the exact "
                "NASA ID prefix was found. Verify its catalog checksum before use.",
            )

        results.append(
            DiscoveryResult(
                record=record,
                status=DiscoveryStatus.AVAILABLE,
                pdf_path=resolved_path,
                warnings=warnings,
                review_flags=review_flags,
            )
        )

    return tuple(results)
