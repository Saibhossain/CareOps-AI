"""Pydantic v2 API and extraction schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class SourceLocation(BaseModel):
    page: Optional[int] = None
    sheet: Optional[str] = None
    row: Optional[int] = None
    cell: Optional[str] = None
    extraction_method: Optional[str] = None
    quote: Optional[str] = None


class ExtractedLineItemSchema(BaseModel):
    description: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    amount: Optional[Decimal] = None
    source_location: Optional[SourceLocation] = None


class ExtractedInvoiceSchema(BaseModel):
    """Strict structured output contract for invoice extraction."""

    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None  # ISO YYYY-MM-DD or raw printed string if ambiguous
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    total: Optional[Decimal] = None
    currency: Optional[str] = None
    line_items: list[ExtractedLineItemSchema] = Field(default_factory=list)
    field_evidence: dict[str, SourceLocation] = Field(default_factory=dict)
    raw_amounts: dict[str, Optional[str]] = Field(default_factory=dict)
    requires_manual_review: bool = True
    review_reasons: list[str] = Field(default_factory=list)
    source_location: Optional[SourceLocation] = None


class ValidationFindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_id: str
    severity: str
    status: str
    field: Optional[str] = None
    expected: Optional[str] = None
    observed: Optional[str] = None
    difference: Optional[str] = None
    message: str
    source_references_json: list[dict[str, Any]] = Field(default_factory=list)


class LineItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    line_index: int
    description: Optional[str] = None
    quantity: Optional[str] = None
    unit_price: Optional[str] = None
    amount: Optional[str] = None
    source_location_json: dict[str, Any] = Field(default_factory=dict)


class CorrectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    field_name: str
    original_value: Optional[str] = None
    corrected_value: Optional[str] = None
    reason: Optional[str] = None
    actor: str
    created_at: datetime


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    record_index: int
    source_location_json: dict[str, Any]
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    raw_invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[str] = None
    tax: Optional[str] = None
    total: Optional[str] = None
    currency: Optional[str] = None
    raw_amounts_json: dict[str, Any] = Field(default_factory=dict)
    field_evidence_json: dict[str, Any] = Field(default_factory=dict)
    requires_manual_review: bool
    review_reasons_json: list[str] = Field(default_factory=list)
    review_status: str
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    review_note: Optional[str] = None
    extraction_provider: str
    extraction_model: str
    prompt_version: str
    schema_version: str
    duplicate_status: str
    duplicate_evidence_json: list[dict[str, Any]] = Field(default_factory=list)
    line_items: list[LineItemOut] = Field(default_factory=list)
    findings: list[ValidationFindingOut] = Field(default_factory=list)
    corrections: list[CorrectionOut] = Field(default_factory=list)


class DocumentPageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    page_number: int
    extraction_method: str
    char_count: int
    ocr_confidence: Optional[float] = None
    ocr_engine: Optional[str] = None
    low_confidence_flag: bool
    warnings_json: list[str] = Field(default_factory=list)
    text_preview: str = ""


class DocumentSheetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sheet_name: str
    sheet_index: int
    row_count: int
    column_count: int
    header_row_index: Optional[int] = None
    headers_json: list[str] = Field(default_factory=list)
    sample_rows_json: list[dict[str, Any]] = Field(default_factory=list)
    warnings_json: list[str] = Field(default_factory=list)


class ProcessingAttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    attempt_number: int
    status: str
    stage_reached: str
    duration_ms: Optional[float] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    parser_version: Optional[str] = None
    ocr_engine: Optional[str] = None
    model_version: Optional[str] = None
    prompt_version: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    status: str
    current_stage: str
    attempt_count: int
    max_attempts: int
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)
    total_duration_ms: Optional[float] = None
    error_stage: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    attempts: list[ProcessingAttemptOut] = Field(default_factory=list)


class DocumentSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    file_extension: str
    detected_mime: str
    file_category: str
    file_size_bytes: int
    sha256_checksum: str
    uploader: str
    status: str
    review_status: str
    page_count: Optional[int] = None
    sheet_count: Optional[int] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    latest_job_id: Optional[str] = None
    invoice_count: int = 0
    finding_error_count: int = 0
    created_at: datetime
    updated_at: datetime


class UploadAcceptedItem(BaseModel):
    document_id: str
    job_id: str
    filename: str
    file_category: str
    status: str
    duplicate_file_of: Optional[str] = None


class UploadRejectedItem(BaseModel):
    filename: str
    error_code: str
    message: str


class UploadResponse(BaseModel):
    accepted: list[UploadAcceptedItem] = Field(default_factory=list)
    rejected: list[UploadRejectedItem] = Field(default_factory=list)


class CorrectionItemIn(BaseModel):
    field_name: Literal[
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "subtotal",
        "tax",
        "total",
        "currency",
    ]
    corrected_value: Optional[str] = None
    reason: Optional[str] = Field(default=None, max_length=500)


class CorrectionRequest(BaseModel):
    corrections: list[CorrectionItemIn] = Field(min_length=1, max_length=20)
    actor: Optional[str] = Field(default=None, max_length=128)


class ApprovalRequest(BaseModel):
    decision: Literal["approved", "rejected"] = "approved"
    note: Optional[str] = Field(default=None, max_length=1000)
    actor: Optional[str] = Field(default=None, max_length=128)


class ReconciliationRunRequest(BaseModel):
    mode: Literal["pdf_vs_spreadsheet", "document_vs_document"] = "pdf_vs_spreadsheet"
    left_document_ids: list[str] = Field(min_length=1)
    right_document_ids: list[str] = Field(min_length=1)
    tolerance: Optional[Decimal] = None


class ReconciliationFieldOut(BaseModel):
    field_name: str
    left_value: Optional[str] = None
    right_value: Optional[str] = None
    status: str
    difference: Optional[str] = None


class ReconciliationMatchOut(BaseModel):
    id: str
    left_document_id: Optional[str] = None
    left_invoice_id: Optional[str] = None
    left_location_json: dict[str, Any] = Field(default_factory=dict)
    right_document_id: Optional[str] = None
    right_invoice_id: Optional[str] = None
    right_location_json: dict[str, Any] = Field(default_factory=dict)
    match_status: str
    match_score: float
    match_basis: str
    requires_review: bool
    field_results: list[ReconciliationFieldOut] = Field(default_factory=list)


class ReconciliationRunOut(BaseModel):
    id: str
    mode: str
    left_document_ids: list[str]
    right_document_ids: list[str]
    status: str
    tolerance: str
    summary: dict[str, Any]
    created_by: str
    created_at: datetime
    matches: list[ReconciliationMatchOut] = Field(default_factory=list)


class SearchResultItem(BaseModel):
    document_id: str
    original_filename: str
    file_category: str
    document_status: str
    review_status: str
    invoice_id: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    total: Optional[str] = None
    currency: Optional[str] = None
    match_mode: str  # keyword, semantic, hybrid
    score: float
    snippet: str
    source_location: dict[str, Any] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    mode: str
    query: Optional[str] = None
    total: int
    page: int
    page_size: int
    semantic_note: Optional[str] = None
    items: list[SearchResultItem] = Field(default_factory=list)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_type: str
    entity_id: str
    event_type: str
    actor: str
    payload_json: dict[str, Any]
    created_at: datetime
