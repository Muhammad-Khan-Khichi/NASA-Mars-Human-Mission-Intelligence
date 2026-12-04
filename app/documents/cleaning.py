"""Conservative, auditable normalization of extracted PDF page text."""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from app.documents.pdf_reader import ExtractedPage


@dataclass(frozen=True)
class CleanedPage:
    """Cleaned page text with the original extraction retained for comparison."""

    page_number: int
    raw_text: str
    text: str
    warnings: tuple[str, ...] = ()


def clean_extracted_pages(
    pages: Iterable[ExtractedPage],
) -> tuple[CleanedPage, ...]:
    """Normalize page text while preserving source text and visible line breaks."""

    return tuple(_clean_page(page) for page in pages)


def _clean_page(page: ExtractedPage) -> CleanedPage:
    text = unicodedata.normalize("NFC", page.text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    null_count = text.count("\x00")
    soft_hyphen_count = text.count("\u00ad")
    text = text.replace("\x00", "").replace("\u00ad", "")

    normalized_lines: list[str] = []
    for line in text.split("\n"):
        line = line.rstrip(" \t")
        if line.strip():
            normalized_lines.append(line)
        elif normalized_lines and normalized_lines[-1] != "":
            normalized_lines.append("")

    while normalized_lines and normalized_lines[-1] == "":
        normalized_lines.pop()

    warnings: list[str] = []
    if null_count:
        warnings.append(f"removed_null_characters:{null_count}")
    if soft_hyphen_count:
        warnings.append(f"removed_soft_hyphens:{soft_hyphen_count}")

    return CleanedPage(
        page_number=page.page_number,
        raw_text=page.text,
        text="\n".join(normalized_lines),
        warnings=tuple(warnings),
    )
