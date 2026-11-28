"""Pure normalization utilities for monetary values, dates, currencies, and identifiers."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

CURRENCY_ISO_RE = re.compile(r"\b(USD|EUR|GBP|CAD|AUD|BDT|INR|JPY|CHF|SGD)\b", re.IGNORECASE)
COMPANY_SUFFIX_RE = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|company|pllc|pc|services|service)\b\.?",
    re.IGNORECASE,
)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d %Y",
    "%b %d %Y",
)


def normalize_invoice_number(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return cleaned or None


def normalize_party_name(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = COMPANY_SUFFIX_RE.sub(" ", value.lower())
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned).strip()
    return cleaned or None


def parse_decimal_safe(raw: object) -> Optional[Decimal]:
    """Parse a printed monetary or numeric string into exact Decimal without float precision loss."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, int) and not isinstance(raw, bool):
        return Decimal(raw)
    if isinstance(raw, float):
        return Decimal(str(raw))

    text = str(raw).strip()
    if not text or text.startswith("[formula_uncached:"):
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    # Strip leading/trailing currency symbols or codes
    text = re.sub(r"\b(USD|EUR|GBP|CAD|AUD|BDT|INR|JPY|CHF|SGD)\b", "", text, flags=re.IGNORECASE)
    text = text.replace("US$", "").replace("CA$", "").replace("AU$", "")
    text = re.sub(r"[$€£৳₹¥]", "", text).strip()

    if text.startswith("-"):
        negative = True
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()

    # Handle European decimal comma vs thousands separator conservatively
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            # 1.234,56 -> 1234.56
            text = text.replace(".", "").replace(",", ".")
        else:
            # 1,234.56 -> 1234.56
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts) == 2 and len(parts[1]) == 2:
            text = f"{parts[0]}.{parts[1]}"
        else:
            text = text.replace(",", "")

    text = text.replace(" ", "")
    if not text:
        return None

    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None

    return -dec if negative and dec > 0 else dec


def parse_date_safe(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    text = str(raw).strip()
    # Strip trailing time component if ISO timestamp
    if "T" in text:
        text = text.split("T", 1)[0]
    text = re.sub(r"\s+", " ", text)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def detect_currency(raw_currency: Optional[str], context_text: str = "") -> Optional[str]:
    """Map explicit ISO codes or unambiguous symbols only; return None if absent/ambiguous."""
    if raw_currency:
        s = raw_currency.strip()
        iso = CURRENCY_ISO_RE.search(s)
        if iso:
            return iso.group(1).upper()
        if "€" in s:
            return "EUR"
        if "£" in s:
            return "GBP"
        if "৳" in s or "BDT" in s.upper():
            return "BDT"
        if "US$" in s.upper():
            return "USD"
        if "CA$" in s.upper():
            return "CAD"
        if "AU$" in s.upper():
            return "AUD"
        if "$" in s:
            # Avoid guessing if competing dollar currency is mentioned in context
            ctx_upper = context_text.upper()
            if "CAD" in ctx_upper or "CA$" in ctx_upper:
                return "CAD"
            if "AUD" in ctx_upper or "AU$" in ctx_upper:
                return "AUD"
            return "USD"

    # Check explicit ISO code in context
    iso_ctx = CURRENCY_ISO_RE.search(context_text)
    if iso_ctx:
        return iso_ctx.group(1).upper()
    if "€" in context_text:
        return "EUR"
    if "£" in context_text:
        return "GBP"
    if "৳" in context_text:
        return "BDT"
    if "US$" in context_text:
        return "USD"
    if "$" in context_text:
        return "USD"
    return None
