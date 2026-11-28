"""SQLAlchemy 2.0 ORM models for CareOps AI."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    file_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_mime: Mapped[str] = mapped_column(String(128), nullable=False)
    file_category: Mapped[str] = mapped_column(String(32), nullable=False)  # pdf, image, excel, csv, unsupported
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    uploader: Mapped[str] = mapped_column(String(128), nullable=False, default="demo-reviewer")

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded", index=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sheet_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    jobs: Mapped[list["ProcessingJob"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    sheets: Mapped[list["DocumentSheet"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    evidence: Mapped[list["ExtractedEvidence"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued", index=True)
    current_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    stage_timings_ms: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    total_duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_stage: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    document: Mapped["Document"] = relationship(back_populates="jobs")
    attempts: Mapped[list["ProcessingAttempt"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class ProcessingAttempt(Base):
    __tablename__ = "processing_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_reached: Mapped[str] = mapped_column(String(32), nullable=False)
    duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parser_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped["ProcessingJob"] = relationship(back_populates="attempts")


class DocumentPage(Base):
    __tablename__ = "document_pages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(32), nullable=False)  # digital_pdf, ocr_pdf, ocr_image, failed
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ocr_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    low_confidence_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    document: Mapped["Document"] = relationship(back_populates="pages")


class DocumentSheet(Base):
    __tablename__ = "document_sheets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_name: Mapped[str] = mapped_column(String(128), nullable=False)
    sheet_index: Mapped[int] = mapped_column(Integer, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    header_row_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    headers_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    sample_rows_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    document: Mapped["Document"] = relationship(back_populates="sheets")


class ExtractedEvidence(Base):
    __tablename__ = "extracted_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # pdf, image, excel, csv
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    row_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cell_ref: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    structured_row_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    document: Mapped["Document"] = relationship(back_populates="evidence")


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_norm_lookup", "normalized_invoice_number", "normalized_supplier_name", "currency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    record_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # Supports multi-row spreadsheets / multi-invoice PDFs
    source_location_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    invoice_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    normalized_invoice_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    invoice_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    raw_invoice_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    normalized_supplier_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    customer_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    subtotal: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    tax: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    total: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True, index=True)
    currency: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    raw_amounts_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    field_evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    review_reasons_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_review", index=True)  # pending_review, approved, rejected
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    extraction_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="heuristic")
    extraction_model: Mapped[str] = mapped_column(String(128), nullable=False, default="heuristic_v1")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="careops_extract_v1.0")
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False, default="invoice_v1.0")
    duplicate_status: Mapped[str] = mapped_column(String(32), nullable=False, default="no_match")
    duplicate_evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    document: Mapped["Document"] = relationship(back_populates="invoices")
    line_items: Mapped[list["InvoiceLineItem"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")
    findings: Mapped[list["ValidationFinding"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")
    corrections: Mapped[list["ManualCorrection"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    line_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    unit_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    source_location_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")


class ValidationFinding(Base):
    __tablename__ = "validation_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # error, warning, info
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # failed, passed, needs_review
    field: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    expected: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    observed: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    difference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    source_references_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    invoice: Mapped["Invoice"] = relationship(back_populates="findings")


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)  # pdf_vs_spreadsheet, document_vs_document
    left_document_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    right_document_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    tolerance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.01"))
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="demo-reviewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    matches: Mapped[list["ReconciliationMatch"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    left_document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    left_invoice_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    left_location_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    right_document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    right_invoice_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    right_location_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    match_status: Mapped[str] = mapped_column(String(32), nullable=False)  # matched, mismatched, missing_in_right, missing_in_left, needs_review
    match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    match_basis: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    run: Mapped["ReconciliationRun"] = relationship(back_populates="matches")
    field_results: Mapped[list["ReconciliationFieldResult"]] = relationship(back_populates="match", cascade="all, delete-orphan")


class ReconciliationFieldResult(Base):
    __tablename__ = "reconciliation_field_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    match_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_matches.id", ondelete="CASCADE"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    left_value: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    right_value: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # match, mismatch, missing_in_left, missing_in_right, not_comparable
    difference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    match: Mapped["ReconciliationMatch"] = relationship(back_populates="field_results")


class ManualCorrection(Base):
    __tablename__ = "manual_corrections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    original_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    corrected_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="demo-reviewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    invoice: Mapped["Invoice"] = relationship(back_populates="corrections")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # document, invoice, job, reconciliation_run
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DocumentChunk(Base):
    """Chunked extracted text + dense vector representation for semantic search."""

    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_location_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(64), nullable=False, default="local_hash_v1")
    embedding_json: Mapped[list[float]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    document: Mapped["Document"] = relationship(back_populates="chunks")
