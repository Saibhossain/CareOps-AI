"""Normalized internal representation for parsed documents across all supported formats."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ParsedPage:
    page_number: int
    extraction_method: str  # digital_pdf, ocr_pdf, ocr_image, failed
    text: str
    ocr_confidence: Optional[float] = None
    ocr_engine: Optional[str] = None
    low_confidence_flag: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class ParsedSheet:
    sheet_name: str
    sheet_index: int
    row_count: int
    column_count: int
    header_row_index: Optional[int]
    headers: list[str]
    rows: list[dict[str, Any]] = field(default_factory=list)  # Includes _row_number and _cell_refs
    warnings: list[str] = field(default_factory=list)


@dataclass
class EvidenceItem:
    source_type: str  # pdf, image, excel, csv
    extraction_method: str
    text: str
    page_number: Optional[int] = None
    sheet_name: Optional[str] = None
    row_number: Optional[int] = None
    cell_ref: Optional[str] = None
    confidence: Optional[float] = None
    structured_row: Optional[dict[str, Any]] = None


@dataclass
class ParsedDocument:
    source_type: str  # pdf, image, excel, csv
    pages: list[ParsedPage] = field(default_factory=list)
    sheets: list[ParsedSheet] = field(default_factory=list)
    evidence: list[EvidenceItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class CorruptDocumentError(Exception):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
