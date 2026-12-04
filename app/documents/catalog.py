"""Loading and validating the NASA document catalog."""

import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.documents.schemas import NasaDocumentId


class CatalogEntry(BaseModel):
    """Fields needed from one NTRS catalog record."""

    model_config = ConfigDict(extra="ignore")

    nasa_id: NasaDocumentId = Field(validation_alias="id")
    title: str | None = None
    authors: str | list[str] | None = None
    publication_date: str | None = None
    abstract: str | None = None
    report_number: str | None = None
    document_type: str | None = None
    center: str | dict[str, Any] | None = None
    subject_categories: str | list[str] | None = None
    topic_folder: str | None = None
    matched_query: str | None = None
    source_url: AnyHttpUrl
    pdf_path: str | None = None
    pdf_url: str | None = None
    sha256: str | None = None
    download_status: str = Field(min_length=1)
    updated_at: str | None = None

    @field_validator(
        "title",
        "publication_date",
        "abstract",
        "report_number",
        "document_type",
        "topic_folder",
        "matched_query",
        "pdf_path",
        "pdf_url",
        "sha256",
        "updated_at",
        mode="before",
    )
    @classmethod
    def normalize_empty_strings(cls, value: Any) -> Any:
        if value == "":
            return None
        return value

    @field_validator("pdf_path")
    @classmethod
    def validate_catalog_pdf_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        path = PurePosixPath(value)
        if (
            "\\" in value
            or path.is_absolute()
            or not value.startswith("data/pdfs/")
            or any(part in {"", ".", ".."} for part in path.parts)
        ):
            raise ValueError(
                "pdf_path must be a relative PDF path under data/pdfs"
            )
        return value


@dataclass(frozen=True)
class LoadedCatalogRecord:
    """A validated catalog row and its source line number."""

    entry: CatalogEntry
    line_number: int


@dataclass(frozen=True)
class CatalogIssue:
    """A catalog row that could not safely be used."""

    line_number: int
    code: str
    message: str
    nasa_id: str | None = None


@dataclass(frozen=True)
class CatalogLoadResult:
    """Valid catalog rows plus row-specific loading issues."""

    records: tuple[LoadedCatalogRecord, ...]
    issues: tuple[CatalogIssue, ...]


def load_catalog(catalog_path: Path) -> CatalogLoadResult:
    """Load valid JSONL rows while reporting malformed and duplicate rows."""

    records: list[LoadedCatalogRecord] = []
    issues: list[CatalogIssue] = []
    seen_ids: dict[str, int] = {}

    with catalog_path.open("r", encoding="utf-8-sig") as catalog_file:
        for line_number, raw_line in enumerate(catalog_file, start=1):
            if not raw_line.strip():
                continue

            try:
                raw_record = json.loads(raw_line)
            except json.JSONDecodeError as error:
                issues.append(
                    CatalogIssue(
                        line_number=line_number,
                        code="invalid_json",
                        message=f"Invalid JSON: {error.msg}",
                    )
                )
                continue

            try:
                entry = CatalogEntry.model_validate(raw_record)
            except ValidationError as error:
                nasa_id = (
                    raw_record.get("id")
                    if isinstance(raw_record, dict)
                    and isinstance(raw_record.get("id"), str)
                    else None
                )
                issues.append(
                    CatalogIssue(
                        line_number=line_number,
                        nasa_id=nasa_id,
                        code="invalid_catalog_record",
                        message=str(error),
                    )
                )
                continue

            first_line = seen_ids.get(entry.nasa_id)
            if first_line is not None:
                issues.append(
                    CatalogIssue(
                        line_number=line_number,
                        nasa_id=entry.nasa_id,
                        code="duplicate_nasa_id",
                        message=(
                            f"NASA ID already appeared on line {first_line}; "
                            "duplicate row was not loaded"
                        ),
                    )
                )
                continue

            seen_ids[entry.nasa_id] = line_number
            records.append(
                LoadedCatalogRecord(entry=entry, line_number=line_number)
            )

    return CatalogLoadResult(records=tuple(records), issues=tuple(issues))
