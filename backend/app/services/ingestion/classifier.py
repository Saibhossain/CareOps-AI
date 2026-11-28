"""File admission control: magic-byte inspection, extension validation, and resource guards."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"}

# Magic signatures
PDF_MAGIC = b"%PDF-"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
TIFF_LE_MAGIC = b"II*\x00"
TIFF_BE_MAGIC = b"MM\x00*"
ZIP_MAGIC = b"PK\x03\x04"
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

DANGEROUS_MAGICS = (
    b"MZ",          # Windows PE executable
    b"\x7fELF",     # Linux ELF executable
    b"\xca\xfe\xba\xbe",  # Mach-O / Java class
    b"\xcf\xfa\xed\xfe",  # Mach-O 64
    b"#!/",         # Shell script
)


class FileValidationError(Exception):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass
class ClassificationResult:
    extension: str
    detected_mime: str
    file_category: str  # pdf, image, excel, csv
    warnings: list[str]


def _extract_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower().strip()


def _looks_like_text_csv(data: bytes) -> bool:
    sample = data[:4096]
    if not sample or b"\x00" in sample:
        return False
    # Reject HTML/script smuggling disguised as CSV
    low = sample.lstrip().lower()
    if low.startswith(b"<!doctype html") or low.startswith(b"<html") or low.startswith(b"<script"):
        return False
    # Check decodability
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = sample.decode(enc)
            printable = sum(1 for ch in text if ch.isprintable() or ch in "\r\n\t")
            return printable / max(len(text), 1) >= 0.90
        except UnicodeDecodeError:
            continue
    return False


def _inspect_xlsx_zip(data: bytes) -> list[str]:
    """Validate that a ZIP file is a genuine OOXML workbook and reject macro payloads."""
    warnings: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            # Guard against zip bombs via total uncompressed size
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > 250 * 1024 * 1024:
                raise FileValidationError(
                    "ZIP_BOMB_REJECTED",
                    "Spreadsheet archive exceeds safe uncompressed size limit.",
                )
            has_workbook = any(n.startswith("xl/") for n in names)
            if not has_workbook:
                raise FileValidationError(
                    "INVALID_XLSX_STRUCTURE",
                    "Uploaded .xlsx file does not contain valid Excel workbook parts.",
                )
            if any("vbaproject.bin" in n.lower() for n in names):
                raise FileValidationError(
                    "MACROS_NOT_ALLOWED",
                    "Macro-enabled Excel workbooks (VBA) are rejected for security.",
                )
    except FileValidationError:
        raise
    except zipfile.BadZipFile as exc:
        raise FileValidationError(
            "CORRUPT_XLSX",
            "Uploaded .xlsx archive is corrupted or unreadable.",
        ) from exc
    return warnings


def classify_and_validate_upload(filename: str, data: bytes) -> ClassificationResult:
    """Validate file size, magic bytes, extension consistency, and macro/script safety."""
    settings = get_settings()
    if not data:
        raise FileValidationError("EMPTY_FILE", "Uploaded file is empty (0 bytes).")

    if len(data) > settings.max_upload_bytes:
        raise FileValidationError(
            "FILE_TOO_LARGE",
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    ext = _extract_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(
            "UNSUPPORTED_FORMAT",
            f"Unsupported file type '.{ext or 'unknown'}'. Allowed: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV.",
        )

    header = data[:16]
    for dangerous in DANGEROUS_MAGICS:
        if header.startswith(dangerous):
            raise FileValidationError(
                "DISALLOWED_BINARY_SIGNATURE",
                "Executable or script binary signatures are not permitted.",
            )

    warnings: list[str] = []

    if ext == "pdf":
        # Allow minor leading whitespace/BOM before %PDF-
        if PDF_MAGIC not in data[:1024]:
            # Still allow corrupt PDFs to enter quarantine/failure state? Wait:
            # If someone uploads a spoofed executable we already rejected it;
            # If it's a corrupted PDF file with .pdf extension, let classifier detect mismatch vs corrupt.
            raise FileValidationError(
                "INVALID_PDF_SIGNATURE",
                "File does not have a valid PDF signature (%PDF-).",
            )
        return ClassificationResult(
            extension="pdf",
            detected_mime="application/pdf",
            file_category="pdf",
            warnings=warnings,
        )

    if ext in ("jpg", "jpeg"):
        if not header.startswith(JPEG_MAGIC):
            raise FileValidationError("INVALID_IMAGE_SIGNATURE", "File does not match JPEG signature.")
        return ClassificationResult(
            extension="jpg",
            detected_mime="image/jpeg",
            file_category="image",
            warnings=warnings,
        )

    if ext == "png":
        if not header.startswith(PNG_MAGIC):
            raise FileValidationError("INVALID_IMAGE_SIGNATURE", "File does not match PNG signature.")
        return ClassificationResult(
            extension="png",
            detected_mime="image/png",
            file_category="image",
            warnings=warnings,
        )

    if ext in ("tif", "tiff"):
        if not (header.startswith(TIFF_LE_MAGIC) or header.startswith(TIFF_BE_MAGIC)):
            raise FileValidationError("INVALID_IMAGE_SIGNATURE", "File does not match TIFF signature.")
        return ClassificationResult(
            extension="tiff",
            detected_mime="image/tiff",
            file_category="image",
            warnings=warnings,
        )

    if ext == "xlsx":
        if not header.startswith(ZIP_MAGIC):
            raise FileValidationError("INVALID_XLSX_SIGNATURE", "File does not match XLSX (OOXML ZIP) signature.")
        warnings.extend(_inspect_xlsx_zip(data))
        return ClassificationResult(
            extension="xlsx",
            detected_mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            file_category="excel",
            warnings=warnings,
        )

    if ext == "xls":
        if not header.startswith(OLE2_MAGIC):
            raise FileValidationError("INVALID_XLS_SIGNATURE", "File does not match legacy XLS (OLE2) signature.")
        return ClassificationResult(
            extension="xls",
            detected_mime="application/vnd.ms-excel",
            file_category="excel",
            warnings=warnings,
        )

    if ext == "csv":
        if not _looks_like_text_csv(data):
            raise FileValidationError("INVALID_CSV_CONTENT", "File does not appear to be valid delimited text CSV.")
        return ClassificationResult(
            extension="csv",
            detected_mime="text/csv",
            file_category="csv",
            warnings=warnings,
        )

    raise FileValidationError("UNSUPPORTED_FORMAT", "Unsupported file format.")
