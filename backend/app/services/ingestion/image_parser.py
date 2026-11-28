"""Raster image parser (JPG, PNG, single-page and multi-frame TIFF) with OCR."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageSequence, UnidentifiedImageError

from app.core.config import get_settings
from app.services.ingestion.models import (
    CorruptDocumentError,
    EvidenceItem,
    ParsedDocument,
    ParsedPage,
)
from app.services.ingestion.ocr_engine import run_ocr_on_image


def parse_image(file_path: Path) -> ParsedDocument:
    """Validate image dimensions against decompression bombs and OCR each frame/page."""
    settings = get_settings()
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels

    try:
        with Image.open(file_path) as img:
            img.load()
            width, height = img.size
            if width <= 0 or height <= 0:
                raise CorruptDocumentError("INVALID_IMAGE_DIMENSIONS", "Image has invalid dimensions.")
            if width * height > settings.max_image_pixels:
                raise CorruptDocumentError(
                    "IMAGE_PIXEL_LIMIT_EXCEEDED",
                    f"Image pixel count ({width}x{height}) exceeds safe limit.",
                )

            parsed = ParsedDocument(
                source_type="image",
                metadata={"width": width, "height": height, "format": img.format},
            )

            frame_num = 0
            for frame in ImageSequence.Iterator(img):
                frame_num += 1
                if frame_num > 100:
                    parsed.warnings.append("Multi-frame TIFF truncated at 100 frames for safety.")
                    break
                try:
                    frame_copy = frame.copy()
                    ocr_res = run_ocr_on_image(frame_copy)
                    parsed.pages.append(
                        ParsedPage(
                            page_number=frame_num,
                            extraction_method="ocr_image",
                            text=ocr_res.text,
                            ocr_confidence=ocr_res.confidence,
                            ocr_engine=ocr_res.engine,
                            low_confidence_flag=ocr_res.low_confidence,
                            warnings=ocr_res.warnings,
                        )
                    )
                    parsed.evidence.append(
                        EvidenceItem(
                            source_type="image",
                            extraction_method="ocr_image",
                            text=ocr_res.text,
                            page_number=frame_num,
                            confidence=ocr_res.confidence,
                        )
                    )
                except Exception as exc:
                    warn = f"Image frame {frame_num} OCR error: {type(exc).__name__}"
                    parsed.warnings.append(warn)
                    parsed.pages.append(
                        ParsedPage(
                            page_number=frame_num,
                            extraction_method="failed",
                            text="",
                            low_confidence_flag=True,
                            warnings=[warn],
                        )
                    )

            parsed.metadata["page_count"] = frame_num
            return parsed
    except CorruptDocumentError:
        raise
    except Image.DecompressionBombError as exc:
        raise CorruptDocumentError("IMAGE_PIXEL_LIMIT_EXCEEDED", "Image exceeds decompression safety limit.") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise CorruptDocumentError("CORRUPT_IMAGE", "Uploaded image is corrupted or cannot be decoded.") from exc
