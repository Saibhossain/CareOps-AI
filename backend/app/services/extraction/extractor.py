"""High-level invoice extraction orchestrator for both unstructured docs and spreadsheets."""

from __future__ import annotations

import re
from typing import Optional

from app.core.config import get_settings
from app.schemas.api import ExtractedInvoiceSchema, SourceLocation
from app.services.extraction.llm_providers import (
    ProviderExtractionResult,
    extract_invoice_from_pages,
)
from app.services.extraction.normalizers import detect_currency, parse_decimal_safe
from app.services.ingestion.models import ParsedDocument

# Canonical column header aliases for spreadsheet invoice/transaction ledgers
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "invoice_number": ("invoice number", "invoice_number", "invoice no", "invoice_no", "invoice #", "inv no", "inv_no", "inv#", "invoice_id", "invoice id"),
    "invoice_date": ("invoice date", "invoice_date", "issue date", "issue_date", "billed date", "date"),
    "supplier_name": ("supplier", "supplier name", "supplier_name", "vendor", "vendor name", "vendor_name", "provider", "issuer"),
    "customer_name": ("customer", "customer name", "customer_name", "client", "client name", "bill to", "billed_to"),
    "subtotal": ("subtotal", "sub total", "sub_total", "net amount", "net_amount"),
    "tax": ("tax", "sales tax", "sales_tax", "vat", "gst", "tax amount", "tax_amount"),
    "total": ("total", "total amount", "total_amount", "grand total", "amount due", "invoice total", "amount"),
    "currency": ("currency", "curr", "ccy", "currency_code"),
}


def _match_column_map(headers: list[str]) -> dict[str, str]:
    """Map canonical invoice field names to actual spreadsheet header names conservatively."""
    mapped: dict[str, str] = {}
    lowered = {re.sub(r"\s+", " ", h.strip().lower()): h for h in headers}
    for field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lowered:
                mapped[field] = lowered[alias]
                break
        if field not in mapped:
            # Conservative substring check avoiding "due date" for invoice_date
            for low_h, orig_h in lowered.items():
                if field == "invoice_date" and "due" in low_h:
                    continue
                if any(alias in low_h for alias in aliases[:4]):
                    mapped[field] = orig_h
                    break
    return mapped


def extract_invoices_from_parsed(
    document_id: str,
    parsed: ParsedDocument,
) -> list[ProviderExtractionResult]:
    """Extract one or more invoice records from a parsed document (PDF, image, Excel, CSV)."""
    settings = get_settings()

    if parsed.source_type in ("pdf", "image"):
        pages = [(p.page_number, p.extraction_method, p.text) for p in parsed.pages]
        if not pages or not any(t.strip() for _, _, t in pages):
            empty_inv = ExtractedInvoiceSchema(
                requires_manual_review=True,
                review_reasons=["No readable text extracted from document."],
                source_location=SourceLocation(page=1),
            )
            return [
                ProviderExtractionResult(
                    invoice=empty_inv,
                    provider="none",
                    model="none",
                    prompt_version=settings.prompt_version,
                    schema_version=settings.schema_version,
                )
            ]
        return [extract_invoice_from_pages(document_id, parsed.source_type, pages)]

    # Spreadsheet / CSV: inspect every sheet and extract candidate invoice rows with exact cell refs
    results: list[ProviderExtractionResult] = []
    for sheet in parsed.sheets:
        col_map = _match_column_map(sheet.headers)
        # Only convert sheets that have at least invoice_number or (supplier + total/amount)
        if not ("invoice_number" in col_map or ("supplier_name" in col_map and "total" in col_map)):
            continue

        for row in sheet.rows:
            row_num: Optional[int] = row.get("_row_number")
            cell_refs: dict[str, str] = row.get("_cell_refs") or {}

            def _get(field: str) -> tuple[Optional[str], Optional[str]]:
                col = col_map.get(field)
                if not col:
                    return None, None
                val = row.get(col)
                return (str(val).strip() if val is not None and str(val).strip() else None), cell_refs.get(col)

            inv_no, inv_no_cell = _get("invoice_number")
            inv_dt, inv_dt_cell = _get("invoice_date")
            supp, supp_cell = _get("supplier_name")
            cust, cust_cell = _get("customer_name")
            sub_raw, sub_cell = _get("subtotal")
            tax_raw, tax_cell = _get("tax")
            tot_raw, tot_cell = _get("total")
            curr_raw, curr_cell = _get("currency")

            # Skip summary/empty rows that have neither invoice_number nor supplier_name
            if not inv_no and not supp:
                continue
            if inv_no and inv_no.lower() in ("total", "grand total", "summary"):
                continue

            evidence: dict[str, SourceLocation] = {}
            for fname, fval, fcell in (
                ("invoice_number", inv_no, inv_no_cell),
                ("invoice_date", inv_dt, inv_dt_cell),
                ("supplier_name", supp, supp_cell),
                ("customer_name", cust, cust_cell),
                ("subtotal", sub_raw, sub_cell),
                ("tax", tax_raw, tax_cell),
                ("total", tot_raw, tot_cell),
                ("currency", curr_raw, curr_cell),
            ):
                if fval is not None:
                    evidence[fname] = SourceLocation(
                        sheet=sheet.sheet_name,
                        row=row_num,
                        cell=fcell,
                        extraction_method=f"{parsed.source_type}_table",
                        quote=f"{fcell or ''}: {fval}"[:160],
                    )

            currency = detect_currency(curr_raw, " ".join(x for x in (sub_raw, tax_raw, tot_raw) if x))
            review_reasons: list[str] = []
            if row.get("_extra_columns"):
                review_reasons.append(f"Row {row_num} had extra unmapped columns in {sheet.sheet_name}.")
            for amt_name, raw_s in (("subtotal", sub_raw), ("tax", tax_raw), ("total", tot_raw)):
                if raw_s and raw_s.startswith("[formula_uncached:"):
                    review_reasons.append(f"{amt_name} contains an uncached Excel formula; manual review required.")

            inv = ExtractedInvoiceSchema(
                invoice_number=inv_no,
                invoice_date=inv_dt,
                supplier_name=supp,
                customer_name=cust,
                subtotal=parse_decimal_safe(sub_raw),
                tax=parse_decimal_safe(tax_raw),
                total=parse_decimal_safe(tot_raw),
                currency=currency,
                line_items=[],
                field_evidence=evidence,
                raw_amounts={"subtotal": sub_raw, "tax": tax_raw, "total": tot_raw},
                requires_manual_review=bool(review_reasons),
                review_reasons=review_reasons,
                source_location=SourceLocation(
                    sheet=sheet.sheet_name,
                    row=row_num,
                    cell=inv_no_cell or tot_cell,
                    extraction_method=f"{parsed.source_type}_table",
                ),
            )
            results.append(
                ProviderExtractionResult(
                    invoice=inv,
                    provider="structured_table",
                    model="table_mapper_v1",
                    prompt_version=settings.prompt_version,
                    schema_version=settings.schema_version,
                )
            )

    return results
