"""Automated tests for multi-format parsers, OCR, and admission security."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.generate_dataset import (
    create_csv_file,
    create_digital_pdf,
    create_invoice_image,
    create_legacy_xls,
    create_multiframe_tiff,
    create_multisheet_xlsx,
    create_scanned_pdf,
)

from app.services.ingestion.classifier import FileValidationError, classify_and_validate_upload
from app.services.ingestion.dispatcher import parse_document
from app.services.ingestion.models import CorruptDocumentError

SAMPLE_SPEC = {
    "invoice_number": "INV-2026-5501",
    "invoice_date": "2026-03-15",
    "supplier_name": "Harbor Home Medical Supply",
    "customer_name": "Cottage Home Care",
    "subtotal": "500.00",
    "tax": "40.00",
    "total": "540.00",
    "currency": "USD",
    "line_items": [
        {"description": "Home Care Monitoring Kit", "quantity": "5", "unit_price": "100.00", "amount": "500.00"}
    ],
}


def test_digital_pdf_and_multipage_parsing(tmp_path: Path):
    pdf_path = tmp_path / "multipage.pdf"
    create_digital_pdf(pdf_path, SAMPLE_SPEC, pages=4)
    cls = classify_and_validate_upload(pdf_path.name, pdf_path.read_bytes())
    assert cls.file_category == "pdf"

    parsed = parse_document(pdf_path, "pdf", "pdf")
    assert len(parsed.pages) == 4
    assert all(p.extraction_method == "digital_pdf" for p in parsed.pages)
    assert "INV-2026-5501" in parsed.pages[0].text
    assert "540.00" in parsed.pages[-1].text


def test_scanned_pdf_routes_to_ocr(tmp_path: Path):
    scan_pdf = tmp_path / "scanned.pdf"
    create_scanned_pdf(scan_pdf, SAMPLE_SPEC)
    parsed = parse_document(scan_pdf, "pdf", "pdf")
    assert len(parsed.pages) == 1
    assert parsed.pages[0].extraction_method == "ocr_pdf"
    assert parsed.pages[0].ocr_confidence is not None
    assert "5501" in parsed.pages[0].text


def test_jpg_png_tiff_image_ocr(tmp_path: Path):
    png = tmp_path / "inv.png"
    jpg = tmp_path / "inv.jpg"
    tif = tmp_path / "inv.tiff"
    create_invoice_image(png, SAMPLE_SPEC, fmt="PNG")
    create_invoice_image(jpg, SAMPLE_SPEC, fmt="JPEG")
    create_multiframe_tiff(tif, SAMPLE_SPEC)

    p_png = parse_document(png, "png", "image")
    p_jpg = parse_document(jpg, "jpg", "image")
    p_tif = parse_document(tif, "tiff", "image")

    assert "5501" in p_png.pages[0].text
    assert "5501" in p_jpg.pages[0].text
    assert len(p_tif.pages) == 2
    assert "5501" in p_tif.pages[0].text


def test_multisheet_xlsx_xls_and_csv_parsers(tmp_path: Path):
    rows = [SAMPLE_SPEC]
    xlsx = tmp_path / "ledger.xlsx"
    xls = tmp_path / "legacy.xls"
    csv_f = tmp_path / "semi.csv"

    create_multisheet_xlsx(xlsx, rows)
    create_legacy_xls(xls, rows)
    create_csv_file(csv_f, rows, delimiter=";", add_malformed_row=True)

    px = parse_document(xlsx, "xlsx", "excel")
    assert len(px.sheets) == 3
    assert any("merged cell" in w.lower() for w in px.warnings)
    assert any("formula" in w.lower() for w in px.warnings)
    ledger_sheet = [s for s in px.sheets if s.sheet_name == "Invoice_Ledger"][0]
    assert ledger_sheet.row_count == 1
    assert ledger_sheet.rows[0]["Invoice Number"] == "INV-2026-5501"

    pl = parse_document(xls, "xls", "excel")
    assert len(pl.sheets) == 1
    assert pl.sheets[0].rows[0]["Invoice Number"] == "INV-2026-5501"

    pc = parse_document(csv_f, "csv", "csv")
    assert pc.metadata["delimiter"] == ";"
    assert pc.sheets[0].row_count == 2  # valid row + malformed row preserved!
    assert any("column" in w.lower() for w in pc.warnings)


def test_corrupt_and_spoofed_files_rejected_safely(tmp_path: Path):
    # Spoofed executable disguised as PDF
    with pytest.raises(FileValidationError) as exc1:
        classify_and_validate_upload("evil.pdf", b"MZ\x90\x00executable")
    assert exc1.value.error_code == "DISALLOWED_BINARY_SIGNATURE"

    # Unsupported extension
    with pytest.raises(FileValidationError) as exc2:
        classify_and_validate_upload("script.sh", b"echo hi")
    assert exc2.value.error_code == "UNSUPPORTED_FORMAT"

    # Macro-enabled XLSX (contains xl/vbaProject.bin)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/vbaProject.bin", b"macro-bytes")
    with pytest.raises(FileValidationError) as exc3:
        classify_and_validate_upload("macros.xlsx", buf.getvalue())
    assert exc3.value.error_code == "MACROS_NOT_ALLOWED"

    # Corrupt PDF fails cleanly in parser without crashing
    corrupt_pdf = tmp_path / "broken.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.7\nnot-really-a-valid-pdf-stream")
    with pytest.raises(CorruptDocumentError) as exc4:
        parse_document(corrupt_pdf, "pdf", "pdf")
    assert exc4.value.error_code == "CORRUPT_PDF"
