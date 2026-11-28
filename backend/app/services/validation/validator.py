"""Deterministic financial validation and explainable duplicate detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Optional

from app.services.extraction.normalizers import (
    normalize_invoice_number,
    normalize_party_name,
    parse_date_safe,
)


@dataclass
class FindingRecord:
    rule_id: str
    severity: str  # error, warning, info
    status: str  # failed, needs_review, passed
    field: Optional[str]
    expected: Optional[str]
    observed: Optional[str]
    difference: Optional[str]
    message: str
    source_references: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class DuplicateAssessment:
    status: str  # confirmed_duplicate, possible_duplicate, no_match
    evidence: list[dict[str, Any]] = field(default_factory=list)


def _fmt_dec(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01'))}"


def validate_invoice_deterministic(
    *,
    invoice_number: Optional[str],
    invoice_date: Optional[date],
    raw_invoice_date: Optional[str],
    supplier_name: Optional[str],
    customer_name: Optional[str],
    subtotal: Optional[Decimal],
    tax: Optional[Decimal],
    total: Optional[Decimal],
    currency: Optional[str],
    line_items: list[dict[str, Any]],
    field_evidence: dict[str, Any],
    rounding_tolerance: Decimal = Decimal("0.01"),
    low_ocr_pages: Optional[list[int]] = None,
    prompt_injection_hits: Optional[list[str]] = None,
) -> list[FindingRecord]:
    """Pure deterministic validation rules using Python Decimal only.

    Never mutates or silently corrects any extracted value.
    """
    findings: list[FindingRecord] = []

    def _ref(field_name: str) -> list[dict[str, Any]]:
        ev = field_evidence.get(field_name)
        return [ev] if isinstance(ev, dict) and ev else []

    # 1. Required fields
    required_checks = [
        ("invoice_number", invoice_number, "Invoice number is missing."),
        ("invoice_date", invoice_date or raw_invoice_date, "Invoice date is missing."),
        ("supplier_name", supplier_name, "Supplier name is missing."),
        ("total", total, "Invoice total amount is missing."),
        ("currency", currency, "Currency is missing or ambiguous."),
    ]
    for field_name, val, msg in required_checks:
        if val is None or (isinstance(val, str) and not val.strip()):
            findings.append(
                FindingRecord(
                    rule_id="REQUIRED_FIELD_MISSING",
                    severity="error" if field_name in ("invoice_number", "total") else "warning",
                    status="failed",
                    field=field_name,
                    expected="non-null value",
                    observed=None,
                    difference=None,
                    message=msg,
                    source_references=_ref(field_name),
                )
            )

    # 2. Date format & sanity checks
    effective_date = invoice_date or parse_date_safe(raw_invoice_date)
    if raw_invoice_date and effective_date is None:
        findings.append(
            FindingRecord(
                rule_id="MALFORMED_INVOICE_DATE",
                severity="error",
                status="failed",
                field="invoice_date",
                expected="valid calendar date (YYYY-MM-DD)",
                observed=raw_invoice_date,
                difference=None,
                message=f"Could not parse printed invoice date '{raw_invoice_date}'.",
                source_references=_ref("invoice_date"),
            )
        )
    elif effective_date is not None:
        today = date.today()
        if effective_date > today + timedelta(days=30):
            findings.append(
                FindingRecord(
                    rule_id="IMPLAUSIBLE_FUTURE_DATE",
                    severity="warning",
                    status="needs_review",
                    field="invoice_date",
                    expected=f"<= {(today + timedelta(days=30)).isoformat()}",
                    observed=effective_date.isoformat(),
                    difference=None,
                    message="Invoice date is more than 30 days in the future; review required.",
                    source_references=_ref("invoice_date"),
                )
            )
        elif effective_date.year < 2000:
            findings.append(
                FindingRecord(
                    rule_id="IMPLAUSIBLE_HISTORICAL_DATE",
                    severity="warning",
                    status="needs_review",
                    field="invoice_date",
                    expected=">= 2000-01-01",
                    observed=effective_date.isoformat(),
                    difference=None,
                    message="Invoice date precedes year 2000; review required.",
                    source_references=_ref("invoice_date"),
                )
            )

    # 3. Amount sanity checks (flag negative/zero values for review rather than auto-rejecting)
    for field_name, amt in (("subtotal", subtotal), ("tax", tax), ("total", total)):
        if amt is not None and amt < Decimal("0"):
            findings.append(
                FindingRecord(
                    rule_id="NEGATIVE_AMOUNT_REVIEW",
                    severity="warning",
                    status="needs_review",
                    field=field_name,
                    expected=">= 0.00",
                    observed=_fmt_dec(amt),
                    difference=None,
                    message=f"{field_name.capitalize()} is negative ({_fmt_dec(amt)}); confirm credit memo or OCR error.",
                    source_references=_ref(field_name),
                )
            )
    if total is not None and total == Decimal("0"):
        findings.append(
            FindingRecord(
                rule_id="ZERO_TOTAL_REVIEW",
                severity="warning",
                status="needs_review",
                field="total",
                expected="> 0.00",
                observed="0.00",
                difference=None,
                message="Invoice total is 0.00; manual confirmation required.",
                source_references=_ref("total"),
            )
        )

    # 4. Subtotal + Tax == Total reconciliation
    if subtotal is not None and total is not None:
        effective_tax = tax if tax is not None else Decimal("0")
        expected_total = subtotal + effective_tax
        diff = total - expected_total
        if abs(diff) > rounding_tolerance:
            findings.append(
                FindingRecord(
                    rule_id="TOTAL_EQUALS_SUBTOTAL_PLUS_TAX",
                    severity="error",
                    status="failed",
                    field="total",
                    expected=_fmt_dec(expected_total),
                    observed=_fmt_dec(total),
                    difference=_fmt_dec(diff),
                    message=(
                        f"Invoice total ({_fmt_dec(total)}) does not equal subtotal ({_fmt_dec(subtotal)}) "
                        f"+ tax ({_fmt_dec(effective_tax)}) = {_fmt_dec(expected_total)} "
                        f"(difference: {_fmt_dec(diff)}, tolerance: {_fmt_dec(rounding_tolerance)})."
                    ),
                    source_references=_ref("subtotal") + _ref("tax") + _ref("total"),
                )
            )

    # 5. Line-item arithmetic and sum-to-subtotal checks
    line_amounts: list[Decimal] = []
    for idx, item in enumerate(line_items):
        qty = item.get("quantity")
        unit_price = item.get("unit_price")
        amount = item.get("amount")
        src = [item["source_location"]] if item.get("source_location") else []

        if amount is not None:
            line_amounts.append(amount)
            if amount < Decimal("0"):
                findings.append(
                    FindingRecord(
                        rule_id="NEGATIVE_LINE_ITEM_AMOUNT",
                        severity="warning",
                        status="needs_review",
                        field=f"line_items[{idx}].amount",
                        expected=">= 0.00",
                        observed=_fmt_dec(amount),
                        difference=None,
                        message=f"Line item #{idx + 1} has a negative amount ({_fmt_dec(amount)}).",
                        source_references=src,
                    )
                )

        if qty is not None and unit_price is not None and amount is not None:
            expected_line = qty * unit_price
            diff = amount - expected_line
            if abs(diff) > rounding_tolerance:
                findings.append(
                    FindingRecord(
                        rule_id="LINE_ITEM_ARITHMETIC_MISMATCH",
                        severity="error",
                        status="failed",
                        field=f"line_items[{idx}].amount",
                        expected=_fmt_dec(expected_line),
                        observed=_fmt_dec(amount),
                        difference=_fmt_dec(diff),
                        message=(
                            f"Line item #{idx + 1} ('{item.get('description') or 'unnamed'}') "
                            f"quantity ({qty}) x unit price ({_fmt_dec(unit_price)}) = {_fmt_dec(expected_line)}, "
                            f"but printed amount is {_fmt_dec(amount)}."
                        ),
                        source_references=src,
                    )
                )

    if line_amounts and subtotal is not None:
        line_sum = sum(line_amounts, Decimal("0"))
        diff = subtotal - line_sum
        if abs(diff) > rounding_tolerance:
            findings.append(
                FindingRecord(
                    rule_id="LINE_ITEMS_SUM_EQUALS_SUBTOTAL",
                    severity="error",
                    status="failed",
                    field="subtotal",
                    expected=_fmt_dec(line_sum),
                    observed=_fmt_dec(subtotal),
                    difference=_fmt_dec(diff),
                    message=(
                        f"Sum of {len(line_amounts)} line item(s) ({_fmt_dec(line_sum)}) "
                        f"does not match printed subtotal ({_fmt_dec(subtotal)})."
                    ),
                    source_references=_ref("subtotal"),
                )
            )

    # 6. OCR quality & prompt-injection flags
    if low_ocr_pages:
        findings.append(
            FindingRecord(
                rule_id="LOW_OCR_CONFIDENCE",
                severity="warning",
                status="needs_review",
                field=None,
                expected="OCR confidence >= configured threshold",
                observed=f"Low-confidence page(s): {', '.join(str(p) for p in low_ocr_pages)}",
                difference=None,
                message="One or more scanned/image pages had low OCR confidence; human verification required.",
                source_references=[{"page": p} for p in low_ocr_pages],
            )
        )

    if prompt_injection_hits:
        findings.append(
            FindingRecord(
                rule_id="PROMPT_INJECTION_DETECTED",
                severity="warning",
                status="needs_review",
                field=None,
                expected="Data-only document content",
                observed=", ".join(prompt_injection_hits[:3]),
                difference=None,
                message="Untrusted document text contained instruction-like phrases that were ignored; manual audit recommended.",
                source_references=[],
            )
        )

    return findings


def detect_duplicate_candidates(
    *,
    current_invoice_id: str,
    current_document_id: str,
    current_file_sha256: str,
    invoice_number: Optional[str],
    supplier_name: Optional[str],
    currency: Optional[str],
    invoice_date: Optional[date],
    total: Optional[Decimal],
    existing_records: list[dict[str, Any]],
    rounding_tolerance: Decimal = Decimal("0.01"),
) -> DuplicateAssessment:
    """Layered, explainable duplicate detection across stored documents/invoices.

    Layer 1: Exact file SHA-256 match (confirmed_duplicate)
    Layer 2: Exact normalized invoice_number + supplier_name + currency (confirmed_duplicate)
    Layer 3: Candidate similarity on supplier + total + date/fuzzy invoice number (possible_duplicate)
    """
    norm_inv = normalize_invoice_number(invoice_number)
    norm_supp = normalize_party_name(supplier_name)
    norm_curr = (currency or "").upper().strip() or None

    confirmed: list[dict[str, Any]] = []
    possible: list[dict[str, Any]] = []

    for rec in existing_records:
        if rec["invoice_id"] == current_invoice_id:
            continue

        # Layer 1: Identical uploaded file checksum across different documents
        if rec["document_id"] != current_document_id and rec.get("sha256_checksum") == current_file_sha256:
            confirmed.append(
                {
                    "layer": "exact_file_checksum",
                    "matched_invoice_id": rec["invoice_id"],
                    "matched_document_id": rec["document_id"],
                    "matched_filename": rec.get("filename"),
                    "reason": "Identical SHA-256 file checksum already ingested.",
                }
            )
            continue

        other_inv = normalize_invoice_number(rec.get("invoice_number"))
        other_supp = normalize_party_name(rec.get("supplier_name"))
        other_curr = (rec.get("currency") or "").upper().strip() or None
        other_total: Optional[Decimal] = rec.get("total")
        other_date: Optional[date] = rec.get("invoice_date")

        # Layer 2: Exact normalized invoice_number + supplier + currency (same source category or same document type)
        # Note: PDF vs Spreadsheet with the same invoice number is a reconciliation pair, NOT a duplicate invoice;
        # we still record cross-format same-invoice-number only if same file_category OR explicitly noted.
        same_family = rec.get("file_category_group") == rec.get("current_file_category_group", True)
        if (
            norm_inv
            and other_inv
            and norm_inv == other_inv
            and norm_supp
            and other_supp
            and norm_supp == other_supp
            and (norm_curr == other_curr or norm_curr is None or other_curr is None)
            and same_family
        ):
            confirmed.append(
                {
                    "layer": "exact_invoice_supplier_currency",
                    "matched_invoice_id": rec["invoice_id"],
                    "matched_document_id": rec["document_id"],
                    "matched_filename": rec.get("filename"),
                    "matched_invoice_number": rec.get("invoice_number"),
                    "reason": "Exact match on normalized invoice number, supplier, and currency.",
                }
            )
            continue

        # Layer 3: Fuzzy / candidate duplicate (requires human review)
        if not same_family:
            continue

        supplier_sim = (
            SequenceMatcher(None, norm_supp, other_supp).ratio()
            if norm_supp and other_supp
            else 0.0
        )
        inv_sim = (
            SequenceMatcher(None, norm_inv, other_inv).ratio()
            if norm_inv and other_inv
            else 0.0
        )
        amount_close = (
            total is not None
            and other_total is not None
            and abs(total - other_total) <= rounding_tolerance
        )
        date_close = (
            invoice_date is not None
            and other_date is not None
            and abs((invoice_date - other_date).days) <= 7
        )

        if (supplier_sim >= 0.85 and amount_close and date_close) or (
            supplier_sim >= 0.85 and inv_sim >= 0.80 and norm_inv != other_inv
        ):
            possible.append(
                {
                    "layer": "fuzzy_candidate",
                    "matched_invoice_id": rec["invoice_id"],
                    "matched_document_id": rec["document_id"],
                    "matched_filename": rec.get("filename"),
                    "matched_invoice_number": rec.get("invoice_number"),
                    "supplier_similarity": round(supplier_sim, 3),
                    "invoice_number_similarity": round(inv_sim, 3),
                    "amount_match": amount_close,
                    "date_within_7_days": date_close,
                    "reason": "Candidate duplicate based on supplier/amount/date or near-identical invoice number; human review required.",
                }
            )

    if confirmed:
        return DuplicateAssessment(status="confirmed_duplicate", evidence=confirmed + possible)
    if possible:
        return DuplicateAssessment(status="possible_duplicate", evidence=possible)
    return DuplicateAssessment(status="no_match", evidence=[])
