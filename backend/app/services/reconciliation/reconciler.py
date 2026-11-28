"""Deterministic PDF-vs-Spreadsheet and Document-vs-Document reconciliation engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Optional

from app.services.extraction.normalizers import normalize_invoice_number, normalize_party_name


@dataclass
class ComparableInvoice:
    document_id: str
    invoice_id: str
    filename: str
    source_location: dict[str, Any]
    invoice_number: Optional[str]
    invoice_date: Optional[date]
    supplier_name: Optional[str]
    customer_name: Optional[str]
    subtotal: Optional[Decimal]
    tax: Optional[Decimal]
    total: Optional[Decimal]
    currency: Optional[str]


@dataclass
class FieldComparison:
    field_name: str
    left_value: Optional[str]
    right_value: Optional[str]
    status: str  # match, mismatch, missing_in_left, missing_in_right, not_comparable
    difference: Optional[str] = None


@dataclass
class MatchComparison:
    left: Optional[ComparableInvoice]
    right: Optional[ComparableInvoice]
    match_status: str  # matched, mismatched, missing_in_right, missing_in_left, needs_review
    match_score: float
    match_basis: str
    requires_review: bool
    field_results: list[FieldComparison] = field(default_factory=list)


def _fmt_decimal(val: Optional[Decimal]) -> Optional[str]:
    if val is None:
        return None
    return f"{val.quantize(Decimal('0.01'))}"


def _compare_fields(
    left: ComparableInvoice,
    right: ComparableInvoice,
    tolerance: Decimal,
) -> list[FieldComparison]:
    results: list[FieldComparison] = []

    # 1. Invoice number (normalized comparison, original preserved)
    l_inv, r_inv = left.invoice_number, right.invoice_number
    if l_inv is None and r_inv is None:
        st = "not_comparable"
    elif l_inv is None:
        st = "missing_in_left"
    elif r_inv is None:
        st = "missing_in_right"
    else:
        st = "match" if normalize_invoice_number(l_inv) == normalize_invoice_number(r_inv) else "mismatch"
    results.append(FieldComparison("invoice_number", l_inv, r_inv, st))

    # 2. Invoice date
    l_dt = left.invoice_date.isoformat() if left.invoice_date else None
    r_dt = right.invoice_date.isoformat() if right.invoice_date else None
    if l_dt is None and r_dt is None:
        st, diff = "not_comparable", None
    elif l_dt is None:
        st, diff = "missing_in_left", None
    elif r_dt is None:
        st, diff = "missing_in_right", None
    elif left.invoice_date == right.invoice_date:
        st, diff = "match", "0 days"
    else:
        days = (left.invoice_date - right.invoice_date).days  # type: ignore[operator]
        st, diff = "mismatch", f"{days:+d} days"
    results.append(FieldComparison("invoice_date", l_dt, r_dt, st, diff))

    # 3. Supplier & customer names (normalized comparison)
    for fname, l_val, r_val in (
        ("supplier_name", left.supplier_name, right.supplier_name),
        ("customer_name", left.customer_name, right.customer_name),
    ):
        if l_val is None and r_val is None:
            st = "not_comparable"
        elif l_val is None:
            st = "missing_in_left"
        elif r_val is None:
            st = "missing_in_right"
        else:
            ln, rn = normalize_party_name(l_val) or "", normalize_party_name(r_val) or ""
            st = "match" if (ln == rn or SequenceMatcher(None, ln, rn).ratio() >= 0.90) else "mismatch"
        results.append(FieldComparison(fname, l_val, r_val, st))

    # 4. Currency
    l_cur = (left.currency or "").upper() or None
    r_cur = (right.currency or "").upper() or None
    if l_cur is None and r_cur is None:
        st = "not_comparable"
    elif l_cur is None:
        st = "missing_in_left"
    elif r_cur is None:
        st = "missing_in_right"
    else:
        st = "match" if l_cur == r_cur else "mismatch"
    results.append(FieldComparison("currency", l_cur, r_cur, st))

    # 5. Monetary fields using exact Decimal
    for fname, l_amt, r_amt in (
        ("subtotal", left.subtotal, right.subtotal),
        ("tax", left.tax, right.tax),
        ("total", left.total, right.total),
    ):
        if l_amt is None and r_amt is None:
            results.append(FieldComparison(fname, None, None, "not_comparable"))
        elif l_amt is None:
            results.append(FieldComparison(fname, None, _fmt_decimal(r_amt), "missing_in_left"))
        elif r_amt is None:
            results.append(FieldComparison(fname, _fmt_decimal(l_amt), None, "missing_in_right"))
        else:
            delta = l_amt - r_amt
            st = "match" if abs(delta) <= tolerance else "mismatch"
            results.append(
                FieldComparison(fname, _fmt_decimal(l_amt), _fmt_decimal(r_amt), st, _fmt_decimal(delta))
            )

    return results


def _score_candidate(
    left: ComparableInvoice,
    right: ComparableInvoice,
    tolerance: Decimal,
) -> tuple[float, str]:
    """Deterministic explainable candidate matching score in [0.0, 1.0]."""
    l_inv = normalize_invoice_number(left.invoice_number)
    r_inv = normalize_invoice_number(right.invoice_number)
    l_supp = normalize_party_name(left.supplier_name)
    r_supp = normalize_party_name(right.supplier_name)

    reasons: list[str] = []
    score = 0.0

    if l_inv and r_inv and l_inv == r_inv:
        score += 0.65
        reasons.append("exact_invoice_number")
    elif l_inv and r_inv:
        sim = SequenceMatcher(None, l_inv, r_inv).ratio()
        if sim >= 0.80:
            score += 0.30 * sim
            reasons.append(f"similar_invoice_number({sim:.2f})")

    if l_supp and r_supp:
        s_sim = SequenceMatcher(None, l_supp, r_supp).ratio()
        if s_sim >= 0.85:
            score += 0.15
            reasons.append("supplier_match")

    if left.total is not None and right.total is not None:
        if abs(left.total - right.total) <= tolerance:
            score += 0.12
            reasons.append("total_match")

    if left.invoice_date and right.invoice_date and left.invoice_date == right.invoice_date:
        score += 0.05
        reasons.append("date_match")

    if left.currency and right.currency and left.currency.upper() == right.currency.upper():
        score += 0.03
        reasons.append("currency_match")

    return round(min(score, 1.0), 4), "+".join(reasons) or "none"


def reconcile_invoice_sets(
    left_records: list[ComparableInvoice],
    right_records: list[ComparableInvoice],
    tolerance: Decimal = Decimal("0.01"),
) -> tuple[list[MatchComparison], dict[str, Any]]:
    """Run deterministic reconciliation without ever auto-modifying source records."""
    matches: list[MatchComparison] = []
    matched_right_ids: set[str] = set()

    for left in left_records:
        scored: list[tuple[float, str, ComparableInvoice]] = []
        for right in right_records:
            if right.invoice_id in matched_right_ids:
                continue
            sc, basis = _score_candidate(left, right, tolerance)
            if sc >= 0.30:
                scored.append((sc, basis, right))

        scored.sort(key=lambda x: x[0], reverse=True)

        if not scored:
            matches.append(
                MatchComparison(
                    left=left,
                    right=None,
                    match_status="missing_in_right",
                    match_score=0.0,
                    match_basis="no_candidate_found",
                    requires_review=True,
                    field_results=[],
                )
            )
            continue

        top_score, top_basis, best_right = scored[0]
        ambiguous = len(scored) > 1 and abs(scored[0][0] - scored[1][0]) < 0.08
        field_results = _compare_fields(left, best_right, tolerance)
        has_mismatch = any(fr.status == "mismatch" for fr in field_results)
        has_missing = any(fr.status in ("missing_in_left", "missing_in_right") for fr in field_results)

        if ambiguous or top_score < 0.60:
            match_status = "needs_review"
            requires_review = True
            basis_str = f"{top_basis} (ambiguous_candidates={len(scored)})" if ambiguous else top_basis
        elif has_mismatch:
            match_status = "mismatched"
            requires_review = True
            basis_str = top_basis
            matched_right_ids.add(best_right.invoice_id)
        else:
            match_status = "matched"
            requires_review = has_missing
            basis_str = top_basis
            matched_right_ids.add(best_right.invoice_id)

        matches.append(
            MatchComparison(
                left=left,
                right=best_right,
                match_status=match_status,
                match_score=top_score,
                match_basis=basis_str,
                requires_review=requires_review,
                field_results=field_results,
            )
        )

    # Record right-side records that were never matched
    for right in right_records:
        if right.invoice_id not in matched_right_ids:
            matches.append(
                MatchComparison(
                    left=None,
                    right=right,
                    match_status="missing_in_left",
                    match_score=0.0,
                    match_basis="unmatched_right_record",
                    requires_review=True,
                    field_results=[],
                )
            )

    summary = {
        "left_count": len(left_records),
        "right_count": len(right_records),
        "matched": sum(1 for m in matches if m.match_status == "matched"),
        "mismatched": sum(1 for m in matches if m.match_status == "mismatched"),
        "needs_review": sum(1 for m in matches if m.match_status == "needs_review"),
        "missing_in_right": sum(1 for m in matches if m.match_status == "missing_in_right"),
        "missing_in_left": sum(1 for m in matches if m.match_status == "missing_in_left"),
    }
    return matches, summary
