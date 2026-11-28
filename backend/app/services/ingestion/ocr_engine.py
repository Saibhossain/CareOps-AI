"""Pluggable OCR engine wrapper (RapidOCR PP-OCRv4 ONNX default, optional Tesseract)."""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    text: str
    confidence: Optional[float]
    engine: str
    low_confidence: bool
    warnings: list[str]


@lru_cache(maxsize=1)
def _get_rapidocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def preprocess_image_for_ocr(image: Image.Image) -> tuple[Image.Image, list[str]]:
    """Apply conservative orientation and contrast normalization for low-quality scans."""
    warnings: list[str] = []
    # Respect EXIF orientation tags safely
    img = ImageOps.exif_transpose(image)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    width, height = img.size
    if width < 600 or height < 600:
        # Upscale small/low-res scans gently for better OCR accuracy
        scale = min(2.0, 1200.0 / max(width, height, 1))
        if scale > 1.1:
            img = img.resize((int(width * scale), int(height * scale)), Image.Resampling.LANCZOS)
            warnings.append(f"Low-resolution image ({width}x{height}) upscaled for OCR.")

    # Measure contrast via grayscale std-dev; gently enhance very low contrast scans
    gray = img.convert("L")
    arr = np.asarray(gray, dtype=np.float32)
    contrast_std = float(arr.std()) if arr.size else 0.0
    if contrast_std < 32.0:
        img = ImageEnhance.Contrast(img).enhance(1.6)
        warnings.append("Low-contrast image detected; applied conservative contrast normalization.")

    return img, warnings


def run_ocr_on_image(image: Image.Image) -> OCRResult:
    """Run configured OCR engine on a PIL Image and return text + confidence."""
    settings = get_settings()
    processed, warnings = preprocess_image_for_ocr(image)

    if settings.ocr_engine == "tesseract" and shutil.which("tesseract"):
        return _run_tesseract(processed, warnings)

    return _run_rapidocr(processed, warnings)


def _run_rapidocr(image: Image.Image, warnings: list[str]) -> OCRResult:
    settings = get_settings()
    ocr = _get_rapidocr()
    rgb = image.convert("RGB")
    img_arr = np.asarray(rgb)
    raw_result, _elapse = ocr(img_arr)

    if not raw_result:
        warnings.append("OCR returned no text regions.")
        return OCRResult(
            text="",
            confidence=0.0,
            engine="rapidocr-onnxruntime",
            low_confidence=True,
            warnings=warnings,
        )

    # Sort detected boxes top-to-bottom, left-to-right for reading order
    def _sort_key(item):
        box = item[0]
        # box is [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
        y_center = sum(pt[1] for pt in box) / 4.0
        x_left = min(pt[0] for pt in box)
        # Bucket lines within ~12px vertical tolerance
        return (int(y_center // 14), x_left)

    sorted_items = sorted(raw_result, key=_sort_key)

    lines: list[str] = []
    current_y_bucket: Optional[int] = None
    current_row: list[str] = []
    confidences: list[float] = []

    for box, txt, score in sorted_items:
        y_center = sum(pt[1] for pt in box) / 4.0
        bucket = int(y_center // 14)
        cleaned_txt = str(txt).strip()
        if not cleaned_txt:
            continue
        confidences.append(float(score))
        if current_y_bucket is None or abs(bucket - current_y_bucket) <= 1:
            current_row.append(cleaned_txt)
            current_y_bucket = bucket if current_y_bucket is None else current_y_bucket
        else:
            lines.append("  ".join(current_row))
            current_row = [cleaned_txt]
            current_y_bucket = bucket

    if current_row:
        lines.append("  ".join(current_row))

    avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
    low_conf = avg_conf < settings.ocr_low_confidence_threshold or len(lines) == 0
    if low_conf:
        warnings.append(
            f"OCR confidence ({avg_conf:.2f}) is below threshold ({settings.ocr_low_confidence_threshold:.2f})."
        )

    return OCRResult(
        text="\n".join(lines),
        confidence=avg_conf,
        engine="rapidocr-onnxruntime",
        low_confidence=low_conf,
        warnings=warnings,
    )


def _run_tesseract(image: Image.Image, warnings: list[str]) -> OCRResult:
    with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
        image.save(tmp.name, format="PNG")
        proc = subprocess.run(
            ["tesseract", tmp.name, "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        text = proc.stdout.strip()
        if proc.returncode != 0:
            warnings.append("Tesseract exited with non-zero status.")
        return OCRResult(
            text=text,
            confidence=None,
            engine="tesseract",
            low_confidence=len(text) < 20,
            warnings=warnings,
        )


def check_ocr_availability() -> dict[str, str]:
    settings = get_settings()
    try:
        import rapidocr_onnxruntime  # noqa: F401
        rapid_ok = True
    except Exception:
        rapid_ok = False
    return {
        "configured": settings.ocr_engine,
        "rapidocr": "available" if rapid_ok else "unavailable",
        "tesseract": "available" if shutil.which("tesseract") else "unavailable",
    }
