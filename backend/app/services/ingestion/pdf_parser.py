"""Streaming page-by-page PDF parser with automatic per-page OCR fallback."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf  # PyMuPDF
from PIL import Image

from app.core.config import get_settings
from app.services.ingestion.models import (
    CorruptDocumentError,
    EvidenceItem,
    ParsedDocument,
    ParsedPage,
)
from app.services.ingestion.ocr_engine import run_ocr_on_image


def parse_pdf(file_path: Path) -> ParsedDocument:
    """Parse digital, scanned, or hybrid multi-page PDFs safely page-by-page.

    Streams pages individually so large PDFs (e.g. ~1000 pages) stay memory-bounded.
    Routes only low-text pages to OCR while preserving embedded text on digital pages.
    """
    settings = get_settings()
    try:
        doc = pymupdf.open(str(file_path))
    except Exception as exc:
        raise CorruptDocumentError("CORRUPT_PDF", "Unable to open PDF file; it may be damaged or malformed.") from exc

    try:
        if doc.is_encrypted:
            raise CorruptDocumentError("ENCRYPTED_PDF", "Password-protected PDFs cannot be processed automatically.")

        page_count = len(doc)
        if page_count == 0:
            raise CorruptDocumentError("EMPTY_PDF", "PDF contains zero pages.")

        if page_count > settings.max_pdf_pages:
            raise CorruptDocumentError(
                "PDF_PAGE_LIMIT_EXCEEDED",
                f"PDF has {page_count} pages, exceeding configured limit of {settings.max_pdf_pages}.",
            )

        parsed = ParsedDocument(
            source_type="pdf",
            metadata={"page_count": page_count, "pdf_has_javascript": bool(doc.metadata.get("creator", "") == "JS")},
        )

        ocr_pages = 0
        digital_pages = 0

        for idx in range(page_count):
            page_num = idx + 1
            try:
                page = doc.load_page(idx)
                raw_text = (page.get_text("text") or "").strip()
                non_ws_len = len("".join(raw_text.split()))

                if non_ws_len >= settings.ocr_min_digital_text_chars:
                    digital_pages += 1
                    parsed.pages.append(
                        ParsedPage(
                            page_number=page_num,
                            extraction_method="digital_pdf",
                            text=raw_text,
                            ocr_confidence=None,
                            ocr_engine=None,
                            low_confidence_flag=False,
                        )
                    )
                    parsed.evidence.append(
                        EvidenceItem(
                            source_type="pdf",
                            extraction_method="digital_pdf",
                            text=raw_text,
                            page_number=page_num,
                            confidence=None,
                        )
                    )
                else:
                    # Render page at controlled DPI and run OCR
                    ocr_pages += 1
                    zoom = settings.ocr_render_dpi / 72.0
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    if pix.width * pix.height > settings.max_image_pixels:
                        # Clamp DPI to stay within safe pixel budget
                        scale = (settings.max_image_pixels / max(pix.width * pix.height, 1)) ** 0.5
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom * scale, zoom * scale), alpha=False)

                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_res = run_ocr_on_image(img)
                    combined_text = ocr_res.text.strip() or raw_text

                    parsed.pages.append(
                        ParsedPage(
                            page_number=page_num,
                            extraction_method="ocr_pdf",
                            text=combined_text,
                            ocr_confidence=ocr_res.confidence,
                            ocr_engine=ocr_res.engine,
                            low_confidence_flag=ocr_res.low_confidence,
                            warnings=ocr_res.warnings,
                        )
                    )
                    parsed.evidence.append(
                        EvidenceItem(
                            source_type="pdf",
                            extraction_method="ocr_pdf",
                            text=combined_text,
                            page_number=page_num,
                            confidence=ocr_res.confidence,
                        )
                    )
            except Exception as page_exc:
                # Isolate page-level failure so other pages continue
                warn = f"Page {page_num} failed to parse cleanly: {type(page_exc).__name__}"
                parsed.warnings.append(warn)
                parsed.pages.append(
                    ParsedPage(
                        page_number=page_num,
                        extraction_method="failed",
                        text="",
                        low_confidence_flag=True,
                        warnings=[warn],
                    )
                )

        parsed.metadata["digital_pages"] = digital_pages
        parsed.metadata["ocr_pages"] = ocr_pages
        return parsed
    finally:
        doc.close()
