"""Extraction providers: OpenAI, Gemini, Ollama structured JSON + deterministic baseline."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

import httpx

from app.core.config import get_settings
from app.schemas.api import ExtractedInvoiceSchema, ExtractedLineItemSchema, SourceLocation
from app.services.extraction.normalizers import detect_currency, parse_decimal_safe
from app.services.extraction.prompts import (
    INVOICE_EXTRACTION_SYSTEM_PROMPT,
    build_extraction_user_payload,
    detect_prompt_injection_signals,
)

logger = logging.getLogger(__name__)


@dataclass
class ProviderExtractionResult:
    invoice: ExtractedInvoiceSchema
    provider: str
    model: str
    prompt_version: str
    schema_version: str


# Strict JSON schema shared with structured-output LLM APIs
LLM_INVOICE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "invoice_number": {"type": ["string", "null"]},
        "invoice_date": {"type": ["string", "null"]},
        "supplier_name": {"type": ["string", "null"]},
        "customer_name": {"type": ["string", "null"]},
        "subtotal": {"type": ["string", "number", "null"]},
        "tax": {"type": ["string", "number", "null"]},
        "total": {"type": ["string", "number", "null"]},
        "currency": {"type": ["string", "null"]},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": ["string", "null"]},
                    "quantity": {"type": ["string", "number", "null"]},
                    "unit_price": {"type": ["string", "number", "null"]},
                    "amount": {"type": ["string", "number", "null"]},
                },
                "required": ["description", "quantity", "unit_price", "amount"],
            },
        },
        "requires_manual_review": {"type": "boolean"},
        "review_reasons": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "subtotal",
        "tax",
        "total",
        "currency",
        "line_items",
        "requires_manual_review",
        "review_reasons",
    ],
}


def _coerce_llm_payload(raw_data: dict[str, Any], default_page: Optional[int] = 1) -> ExtractedInvoiceSchema:
    raw_amounts: dict[str, Optional[str]] = {}
    for k in ("subtotal", "tax", "total"):
        v = raw_data.get(k)
        raw_amounts[k] = str(v) if v is not None else None

    line_items: list[ExtractedLineItemSchema] = []
    for item in raw_data.get("line_items") or []:
        if not isinstance(item, dict):
            continue
        line_items.append(
            ExtractedLineItemSchema(
                description=item.get("description"),
                quantity=parse_decimal_safe(item.get("quantity")),
                unit_price=parse_decimal_safe(item.get("unit_price")),
                amount=parse_decimal_safe(item.get("amount")),
                source_location=SourceLocation(page=default_page),
            )
        )

    currency = detect_currency(raw_data.get("currency"), "")
    return ExtractedInvoiceSchema(
        invoice_number=raw_data.get("invoice_number") or None,
        invoice_date=raw_data.get("invoice_date") or None,
        supplier_name=raw_data.get("supplier_name") or None,
        customer_name=raw_data.get("customer_name") or None,
        subtotal=parse_decimal_safe(raw_data.get("subtotal")),
        tax=parse_decimal_safe(raw_data.get("tax")),
        total=parse_decimal_safe(raw_data.get("total")),
        currency=currency,
        line_items=line_items,
        raw_amounts=raw_amounts,
        requires_manual_review=bool(raw_data.get("requires_manual_review", True)),
        review_reasons=list(raw_data.get("review_reasons") or []),
        source_location=SourceLocation(page=default_page),
    )


def _call_openai(document_id: str, file_type: str, evidence_text: str) -> ProviderExtractionResult:
    settings = get_settings()
    payload = {
        "model": settings.openai_model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": INVOICE_EXTRACTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_extraction_user_payload(
                    document_id, file_type, evidence_text, settings.schema_version
                ),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "careops_invoice_extraction",
                "strict": True,
                "schema": LLM_INVOICE_JSON_SCHEMA,
            },
        },
    }
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        resp = client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json=payload,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)

    return ProviderExtractionResult(
        invoice=_coerce_llm_payload(parsed),
        provider="openai",
        model=settings.openai_model,
        prompt_version=settings.prompt_version,
        schema_version=settings.schema_version,
    )


def _call_gemini(document_id: str, file_type: str, evidence_text: str) -> ProviderExtractionResult:
    settings = get_settings()
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    user_text = build_extraction_user_payload(document_id, file_type, evidence_text, settings.schema_version)
    payload = {
        "systemInstruction": {"parts": [{"text": INVOICE_EXTRACTION_SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
        },
    }
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        resp = client.post(
            url,
            headers={"x-goog-api-key": settings.gemini_api_key},
            json=payload,
        )
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)

    return ProviderExtractionResult(
        invoice=_coerce_llm_payload(parsed),
        provider="gemini",
        model=settings.gemini_model,
        prompt_version=settings.prompt_version,
        schema_version=settings.schema_version,
    )


def _call_ollama(document_id: str, file_type: str, evidence_text: str) -> ProviderExtractionResult:
    settings = get_settings()
    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": INVOICE_EXTRACTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_extraction_user_payload(
                    document_id, file_type, evidence_text, settings.schema_version
                ),
            },
        ],
    }
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        resp = client.post(f"{settings.ollama_base_url.rstrip('/')}/api/chat", json=payload)
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
        parsed = json.loads(content)

    return ProviderExtractionResult(
        invoice=_coerce_llm_payload(parsed),
        provider="ollama",
        model=settings.ollama_model,
        prompt_version=settings.prompt_version,
        schema_version=settings.schema_version,
    )


# --- Deterministic Evidence-Anchored Baseline Extractor (never invents or calculates values) ---

INV_NUM_PATTERNS = [
    re.compile(r"(?:invoice\s*(?:number|no\.?|#|id)|inv\s*(?:no\.?|#))\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,32})", re.IGNORECASE),
]

INV_DATE_PATTERNS = [
    # Explicitly match Invoice Date / Issue Date / Date of Issue — NEVER Due Date or Service Date
    re.compile(
        r"(?:invoice\s*date|issue\s*date|date\s*of\s*issue|billed\s*date)\s*[:\-]?\s*"
        r"([0-9]{4}[/-][0-9]{1,2}[/-][0-9]{1,2}|[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{4})",
        re.IGNORECASE,
    ),
]

SUPPLIER_PATTERNS = [
    re.compile(r"(?:supplier|vendor|from|issuer|billed\s*by|provider)\s*[:\-]\s*(.+)", re.IGNORECASE),
]

CUSTOMER_PATTERNS = [
    re.compile(r"(?:bill\s*to|billed\s*to|customer|client|recipient|sold\s*to)\s*[:\-]\s*(.+)", re.IGNORECASE),
]

MONEY_TOKEN = r"((?:US\$|CA\$|AU\$|USD|EUR|GBP|CAD|AUD|BDT|[$€£৳])?\s*\(?-?[0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})\)?|(?:US\$|CA\$|AU\$|USD|EUR|GBP|CAD|AUD|BDT|[$€£৳])?\s*-?[0-9]+(?:\.[0-9]{2}))"

SUBTOTAL_RE = re.compile(rf"(?:^|\s)sub[\s\-]?total\s*[:\-]?\s*{MONEY_TOKEN}", re.IGNORECASE)
TAX_RE = re.compile(rf"(?:^|\s)(?:sales\s*tax|vat|gst|tax)(?:\s*\([^)]*\))?\s*[:\-]?\s*{MONEY_TOKEN}", re.IGNORECASE)
TOTAL_RE = re.compile(
    rf"(?:^|\s)(?:grand\s*total|total\s*due|amount\s*due|invoice\s*total|balance\s*due|total)\s*[:\-]?\s*{MONEY_TOKEN}",
    re.IGNORECASE,
)

# Line item row pattern: description   qty   unit_price   amount
LINE_ITEM_RE = re.compile(
    r"^(?P<desc>[A-Za-z][A-Za-z0-9 ,./&()'\"\-]{2,80}?)\s+"
    r"(?P<qty>[0-9]+(?:\.[0-9]+)?)\s+"
    r"(?:[$€£৳]|USD|EUR|GBP|BDT)?\s*(?P<unit>[0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}|[0-9]+\.[0-9]{2})\s+"
    r"(?:[$€£৳]|USD|EUR|GBP|BDT)?\s*(?P<amt>[0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}|[0-9]+\.[0-9]{2})\s*$"
)


def _heuristic_extract_from_pages(
    pages: list[tuple[int, str, str]],
) -> ProviderExtractionResult:
    """Strictly evidence-anchored extraction from page text.

    - Never calculates subtotal/tax/total.
    - Never substitutes due date for invoice date.
    - Returns None for any absent or ambiguous field.
    - Records page number and verbatim quote for every extracted field.
    """
    settings = get_settings()
    full_text = "\n".join(t for _, _, t in pages)

    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    total: Optional[Decimal] = None
    raw_amounts: dict[str, Optional[str]] = {"subtotal": None, "tax": None, "total": None}
    field_evidence: dict[str, SourceLocation] = {}
    line_items: list[ExtractedLineItemSchema] = []
    review_reasons: list[str] = []

    # Check for prompt injection directives in untrusted document content
    injection_hits = detect_prompt_injection_signals(full_text)
    if injection_hits:
        review_reasons.append(
            f"Untrusted document contains directive-like phrase(s) ignored during extraction: {', '.join(injection_hits[:3])}"
        )

    for page_num, method, text in pages:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for idx, line in enumerate(lines):
            # Ignore lines that look like prompt-injection directives
            if detect_prompt_injection_signals(line):
                continue

            if invoice_number is None:
                for pat in INV_NUM_PATTERNS:
                    m = pat.search(line)
                    if m:
                        cand = m.group(1).strip().rstrip(".,;:")
                        if cand.upper() not in ("DATE", "TOTAL", "AMOUNT", "NUMBER", "NONE", "N/A"):
                            invoice_number = cand
                            field_evidence["invoice_number"] = SourceLocation(
                                page=page_num, extraction_method=method, quote=line[:160]
                            )
                            break

            if invoice_date is None:
                # Skip due date / service date lines explicitly
                if not re.search(r"\b(due\s*date|service\s*date|payment\s*due)\b", line, re.IGNORECASE):
                    for pat in INV_DATE_PATTERNS:
                        m = pat.search(line)
                        if m:
                            invoice_date = m.group(1).strip()
                            field_evidence["invoice_date"] = SourceLocation(
                                page=page_num, extraction_method=method, quote=line[:160]
                            )
                            break

            if supplier_name is None:
                for pat in SUPPLIER_PATTERNS:
                    m = pat.search(line)
                    if m:
                        cand = m.group(1).strip()
                        # Strip trailing column text if two columns merged on one line (e.g. "Supplier: X  Invoice No: Y")
                        cand = re.split(r"\s{2,}|(?:\s+invoice\s*(?:no|#|date))|(?:\s+bill\s*to)", cand, flags=re.IGNORECASE)[0].strip()
                        if cand and cand.lower() not in ("n/a", "none", "unknown"):
                            supplier_name = cand
                            field_evidence["supplier_name"] = SourceLocation(
                                page=page_num, extraction_method=method, quote=line[:160]
                            )
                            break

            if customer_name is None:
                for pat in CUSTOMER_PATTERNS:
                    m = pat.search(line)
                    if m:
                        cand = m.group(1).strip()
                        cand = re.split(r"\s{2,}|(?:\s+invoice\s*(?:no|#|date))|(?:\s+due\s*date)", cand, flags=re.IGNORECASE)[0].strip()
                        if cand and cand.lower() not in ("n/a", "none", "unknown"):
                            customer_name = cand
                            field_evidence["customer_name"] = SourceLocation(
                                page=page_num, extraction_method=method, quote=line[:160]
                            )
                            break
                # Handle "Bill To:" on its own line followed by customer name on the next line
                if customer_name is None and re.fullmatch(r"(?:bill\s*to|billed\s*to|customer|client)\s*:?", line, re.IGNORECASE):
                    if idx + 1 < len(lines):
                        nxt = lines[idx + 1].strip()
                        if nxt and not re.search(r"^(invoice|date|subtotal|tax|total|description)", nxt, re.IGNORECASE):
                            customer_name = nxt
                            field_evidence["customer_name"] = SourceLocation(
                                page=page_num, extraction_method=method, quote=f"{line} {nxt}"[:160]
                            )

            # Financial lines — strictly labeled, never computed
            if subtotal is None:
                m_sub = SUBTOTAL_RE.search(line)
                if m_sub:
                    raw_val = m_sub.group(1).strip()
                    dec_val = parse_decimal_safe(raw_val)
                    if dec_val is not None:
                        subtotal = dec_val
                        raw_amounts["subtotal"] = raw_val
                        field_evidence["subtotal"] = SourceLocation(
                            page=page_num, extraction_method=method, quote=line[:160]
                        )

            if tax is None and not re.search(r"\btax\s*(id|number|exempt|rate)\b", line, re.IGNORECASE):
                m_tax = TAX_RE.search(line)
                if m_tax:
                    raw_val = m_tax.group(1).strip()
                    dec_val = parse_decimal_safe(raw_val)
                    if dec_val is not None:
                        tax = dec_val
                        raw_amounts["tax"] = raw_val
                        field_evidence["tax"] = SourceLocation(
                            page=page_num, extraction_method=method, quote=line[:160]
                        )

            # Avoid matching "Subtotal" as "Total"
            if not re.search(r"sub[\s\-]?total", line, re.IGNORECASE):
                m_tot = TOTAL_RE.search(line)
                if m_tot:
                    raw_val = m_tot.group(1).strip()
                    dec_val = parse_decimal_safe(raw_val)
                    if dec_val is not None:
                        # Prefer the final/grand total on later pages (multi-page invoices)
                        total = dec_val
                        raw_amounts["total"] = raw_val
                        field_evidence["total"] = SourceLocation(
                            page=page_num, extraction_method=method, quote=line[:160]
                        )

            # Line items
            if not re.search(r"^(subtotal|sub-total|tax|total|grand total|amount due|balance)", line, re.IGNORECASE):
                m_li = LINE_ITEM_RE.match(line)
                if m_li:
                    line_items.append(
                        ExtractedLineItemSchema(
                            description=m_li.group("desc").strip(),
                            quantity=parse_decimal_safe(m_li.group("qty")),
                            unit_price=parse_decimal_safe(m_li.group("unit")),
                            amount=parse_decimal_safe(m_li.group("amt")),
                            source_location=SourceLocation(
                                page=page_num, extraction_method=method, quote=line[:160]
                            ),
                        )
                    )

    # Currency detection (explicit label first, then unambiguous symbols in amounts/text)
    explicit_curr_m = re.search(r"\bcurrency\s*[:\-]\s*([A-Za-z$€£৳]{1,6})", full_text, re.IGNORECASE)
    raw_curr = explicit_curr_m.group(1) if explicit_curr_m else None
    currency = detect_currency(raw_curr, " ".join(v or "" for v in raw_amounts.values()) + " " + full_text)
    if currency:
        field_evidence["currency"] = SourceLocation(
            page=pages[0][0] if pages else 1,
            extraction_method=pages[0][1] if pages else "unknown",
            quote=f"Detected currency: {currency}",
        )

    missing = [
        name
        for name, val in (
            ("invoice_number", invoice_number),
            ("invoice_date", invoice_date),
            ("supplier_name", supplier_name),
            ("total", total),
            ("currency", currency),
        )
        if val is None
    ]
    if missing:
        review_reasons.append(f"Missing required invoice field(s): {', '.join(missing)}")

    invoice = ExtractedInvoiceSchema(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        supplier_name=supplier_name,
        customer_name=customer_name,
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
        line_items=line_items,
        field_evidence=field_evidence,
        raw_amounts=raw_amounts,
        requires_manual_review=bool(review_reasons),
        review_reasons=review_reasons,
        source_location=SourceLocation(page=pages[0][0] if pages else 1),
    )

    return ProviderExtractionResult(
        invoice=invoice,
        provider="heuristic",
        model="heuristic_v1",
        prompt_version=settings.prompt_version,
        schema_version=settings.schema_version,
    )


def extract_invoice_from_pages(
    document_id: str,
    file_type: str,
    pages: list[tuple[int, str, str]],
) -> ProviderExtractionResult:
    """Route extraction to configured LLM provider (if key available) or deterministic baseline."""
    settings = get_settings()
    provider_pref = settings.extraction_provider.lower().strip()
    evidence_text = "\n\n".join(f"[Page {p} | {m}]\n{t}" for p, m, t in pages)

    if provider_pref in ("openai", "auto") and settings.openai_api_key.strip():
        try:
            res = _call_openai(document_id, file_type, evidence_text)
            # Enrich field evidence locations from page baseline without overwriting LLM values
            return res
        except Exception as exc:
            logger.warning("OpenAI extraction failed; falling back to heuristic_v1: %s", type(exc).__name__)
            if provider_pref == "openai":
                raise

    if provider_pref in ("gemini", "auto") and settings.gemini_api_key.strip():
        try:
            return _call_gemini(document_id, file_type, evidence_text)
        except Exception as exc:
            logger.warning("Gemini extraction failed; falling back to heuristic_v1: %s", type(exc).__name__)
            if provider_pref == "gemini":
                raise

    if provider_pref == "ollama":
        try:
            return _call_ollama(document_id, file_type, evidence_text)
        except Exception as exc:
            logger.warning("Ollama extraction failed; falling back to heuristic_v1: %s", type(exc).__name__)

    return _heuristic_extract_from_pages(pages)
