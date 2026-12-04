"""Tests for conservative extracted-text normalization."""

from app.documents.cleaning import clean_extracted_pages
from app.documents.pdf_reader import ExtractedPage


def test_cleaning_normalizes_unicode_line_endings_and_excess_blank_lines() -> None:
    raw_text = "  Cafe\u0301  \r\n\r\n\r\nMission  \t\n"

    cleaned = clean_extracted_pages((ExtractedPage(1, raw_text),))[0]

    assert cleaned.raw_text == raw_text
    assert cleaned.text == "  Café\n\nMission"
    assert cleaned.warnings == ()


def test_cleaning_preserves_visible_hyphens_indentation_and_repeated_lines() -> None:
    raw_text = "NASA\nNASA\n  deep-\nspace\n  1.2 kW\n"

    cleaned = clean_extracted_pages((ExtractedPage(4, raw_text),))[0]

    assert cleaned.text == raw_text.rstrip()
    assert cleaned.page_number == 4


def test_removed_control_characters_are_reported() -> None:
    raw_text = "Mars\x00 mis\u00adhyphen"

    cleaned = clean_extracted_pages((ExtractedPage(2, raw_text),))[0]

    assert cleaned.raw_text == raw_text
    assert cleaned.text == "Mars mishyphen"
    assert cleaned.warnings == (
        "removed_null_characters:1",
        "removed_soft_hyphens:1",
    )


def test_empty_page_remains_empty() -> None:
    cleaned = clean_extracted_pages((ExtractedPage(3, "\r\n \t\r\n"),))[0]

    assert cleaned.text == ""
    assert cleaned.raw_text == "\r\n \t\r\n"
