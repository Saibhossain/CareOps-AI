"""Format dispatcher routing validated files to the proper parser adapter."""

from __future__ import annotations

from pathlib import Path

from app.services.ingestion.image_parser import parse_image
from app.services.ingestion.models import CorruptDocumentError, ParsedDocument
from app.services.ingestion.pdf_parser import parse_pdf
from app.services.ingestion.spreadsheet_parser import parse_csv, parse_xls, parse_xlsx


def parse_document(file_path: Path, extension: str, file_category: str) -> ParsedDocument:
    ext = extension.lower().strip(".")
    if file_category == "pdf" or ext == "pdf":
        return parse_pdf(file_path)
    if file_category == "image" or ext in ("jpg", "jpeg", "png", "tif", "tiff"):
        return parse_image(file_path)
    if ext == "xlsx":
        return parse_xlsx(file_path)
    if ext == "xls":
        return parse_xls(file_path)
    if file_category == "csv" or ext == "csv":
        return parse_csv(file_path)
    raise CorruptDocumentError("UNSUPPORTED_FORMAT", f"No parser available for '.{ext}'.")
