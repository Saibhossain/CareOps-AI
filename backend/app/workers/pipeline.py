"""Idempotent end-to-end document processing pipeline."""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import database
from app.core.config import get_settings
from app.core.storage import get_storage
from app.models.entities import (
    AuditEvent,
    Document,
    DocumentPage,
    DocumentSheet,
    ExtractedEvidence,
    Invoice,
    InvoiceLineItem,
    ProcessingAttempt,
    ProcessingJob,
    ValidationFinding,
    utcnow,
)
from app.services.extraction.extractor import extract_invoices_from_parsed
from app.services.extraction.normalizers import (
    normalize_invoice_number,
    normalize_party_name,
    parse_date_safe,
)
from app.services.extraction.prompts import detect_prompt_injection_signals
from app.services.ingestion.dispatcher import parse_document
from app.services.ingestion.models import CorruptDocumentError
from app.services.search.search_service import index_document_chunks
from app.services.validation.validator import (
    detect_duplicate_candidates,
    validate_invoice_deterministic,
)

logger = logging.getLogger(__name__)


def _category_group(file_category: str) -> str:
    return "unstructured" if file_category in ("pdf", "image") else "spreadsheet"


def _load_existing_invoice_index(db: Session, current_category: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Invoice, Document)
        .join(Document, Invoice.document_id == Document.id)
    ).all()
    curr_group = _category_group(current_category)
    records: list[dict[str, Any]] = []
    for inv, doc in rows:
        records.append(
            {
                "invoice_id": inv.id,
                "document_id": doc.id,
                "filename": doc.original_filename,
                "sha256_checksum": doc.sha256_checksum,
                "invoice_number": inv.invoice_number,
                "supplier_name": inv.supplier_name,
                "currency": inv.currency,
                "invoice_date": inv.invoice_date,
                "total": inv.total,
                "file_category_group": _category_group(doc.file_category),
                "current_file_category_group": curr_group,
            }
        )
    return records


def run_processing_job(job_id: str) -> str:
    """Execute full stage-tracked pipeline for a job idempotently."""
    settings = get_settings()
    storage = get_storage()
    db: Session = database.SessionLocal()
    overall_start = time.perf_counter()

    try:
        job = db.get(ProcessingJob, job_id)
        if not job:
            logger.error("Job %s not found", job_id)
            return "not_found"

        doc = db.get(Document, job.document_id)
        if not doc:
            job.status = "failed"
            job.error_code = "DOCUMENT_NOT_FOUND"
            job.error_message = "Associated document record was not found."
            db.commit()
            return "failed"

        job.attempt_count += 1
        job.started_at = utcnow()
        job.status = "validating_file"
        job.current_stage = "validating_file"
        job.error_stage = None
        job.error_code = None
        job.error_message = None
        doc.status = "validating_file"
        doc.error_code = None
        doc.error_message = None

        attempt = ProcessingAttempt(
            job_id=job.id,
            attempt_number=job.attempt_count,
            status="running",
            stage_reached="validating_file",
            parser_version=settings.parser_version,
            ocr_engine=settings.ocr_engine,
            prompt_version=settings.prompt_version,
            started_at=utcnow(),
        )
        db.add(attempt)
        db.commit()

        stage_timings: dict[str, float] = {}

        def _transition(stage: str) -> float:
            job.status = stage
            job.current_stage = stage
            doc.status = stage
            attempt.stage_reached = stage
            db.commit()
            return time.perf_counter()

        try:
            # Stage 1: Validate stored file availability
            t0 = time.perf_counter()
            file_path = storage.get_local_path(doc.storage_key)
            if not file_path.exists():
                raise CorruptDocumentError("STORAGE_MISSING", "Stored source file could not be found.")
            stage_timings["validating_file"] = round((time.perf_counter() - t0) * 1000, 2)

            # Stage 2: Parsing (and OCR when required)
            t0 = _transition("parsing")
            parsed = parse_document(file_path, doc.file_extension, doc.file_category)
            stage_timings["parsing"] = round((time.perf_counter() - t0) * 1000, 2)

            used_ocr = any(p.extraction_method in ("ocr_pdf", "ocr_image") for p in parsed.pages)
            if used_ocr:
                job.current_stage = "ocr"
                attempt.stage_reached = "ocr"
                db.commit()

            # Clear prior derived artifacts idempotently before saving fresh outputs
            db.query(DocumentPage).filter(DocumentPage.document_id == doc.id).delete()
            db.query(DocumentSheet).filter(DocumentSheet.document_id == doc.id).delete()
            db.query(ExtractedEvidence).filter(ExtractedEvidence.document_id == doc.id).delete()
            db.query(Invoice).filter(Invoice.document_id == doc.id).delete()
            db.flush()

            low_ocr_pages: list[int] = []
            for p in parsed.pages:
                if p.low_confidence_flag:
                    low_ocr_pages.append(p.page_number)
                db.add(
                    DocumentPage(
                        document_id=doc.id,
                        page_number=p.page_number,
                        extraction_method=p.extraction_method,
                        text=p.text,
                        char_count=len(p.text),
                        ocr_confidence=p.ocr_confidence,
                        ocr_engine=p.ocr_engine,
                        low_confidence_flag=p.low_confidence_flag,
                        warnings_json=p.warnings,
                    )
                )

            for s in parsed.sheets:
                sample_rows = [
                    {k: v for k, v in r.items() if not k.startswith("_")}
                    for r in s.rows[:25]
                ]
                db.add(
                    DocumentSheet(
                        document_id=doc.id,
                        sheet_name=s.sheet_name,
                        sheet_index=s.sheet_index,
                        row_count=s.row_count,
                        column_count=s.column_count,
                        header_row_index=s.header_row_index,
                        headers_json=s.headers,
                        sample_rows_json=sample_rows,
                        warnings_json=s.warnings,
                    )
                )

            all_text_parts: list[str] = []
            for ev in parsed.evidence:
                all_text_parts.append(ev.text)
                db.add(
                    ExtractedEvidence(
                        document_id=doc.id,
                        source_type=ev.source_type,
                        page_number=ev.page_number,
                        sheet_name=ev.sheet_name,
                        row_number=ev.row_number,
                        cell_ref=ev.cell_ref,
                        extraction_method=ev.extraction_method,
                        confidence=ev.confidence,
                        text=ev.text,
                        structured_row_json=ev.structured_row,
                    )
                )

            doc.page_count = len(parsed.pages) if parsed.pages else parsed.metadata.get("page_count")
            doc.sheet_count = len(parsed.sheets) if parsed.sheets else parsed.metadata.get("sheet_count")
            doc.metadata_json = {
                **(doc.metadata_json or {}),
                **parsed.metadata,
                "parse_warnings": parsed.warnings,
            }
            db.flush()

            # Stage 3: Structured AI / Table Extraction
            t0 = _transition("extracting")
            extracted_list = extract_invoices_from_parsed(doc.id, parsed)
            stage_timings["extracting"] = round((time.perf_counter() - t0) * 1000, 2)

            # Stage 4: Deterministic Financial Validation & Duplicate Detection
            t0 = _transition("validating_data")
            injection_hits = detect_prompt_injection_signals("\n".join(all_text_parts))
            existing_index = _load_existing_invoice_index(db, doc.file_category)
            any_needs_review = bool(parsed.warnings or low_ocr_pages or injection_hits)
            last_model_version = "none"

            for rec_idx, ext_res in enumerate(extracted_list):
                inv_schema = ext_res.invoice
                last_model_version = f"{ext_res.provider}:{ext_res.model}"
                parsed_dt = parse_date_safe(inv_schema.invoice_date)
                field_ev_dict = {k: v.model_dump() for k, v in inv_schema.field_evidence.items()}

                inv_row = Invoice(
                    document_id=doc.id,
                    record_index=rec_idx,
                    source_location_json=inv_schema.source_location.model_dump()
                    if inv_schema.source_location
                    else {},
                    invoice_number=inv_schema.invoice_number,
                    normalized_invoice_number=normalize_invoice_number(inv_schema.invoice_number),
                    invoice_date=parsed_dt,
                    raw_invoice_date=inv_schema.invoice_date,
                    supplier_name=inv_schema.supplier_name,
                    normalized_supplier_name=normalize_party_name(inv_schema.supplier_name),
                    customer_name=inv_schema.customer_name,
                    subtotal=inv_schema.subtotal,
                    tax=inv_schema.tax,
                    total=inv_schema.total,
                    currency=inv_schema.currency,
                    raw_amounts_json=inv_schema.raw_amounts,
                    field_evidence_json=field_ev_dict,
                    requires_manual_review=inv_schema.requires_manual_review,
                    review_reasons_json=list(inv_schema.review_reasons),
                    review_status="pending_review",
                    extraction_provider=ext_res.provider,
                    extraction_model=ext_res.model,
                    prompt_version=ext_res.prompt_version,
                    schema_version=ext_res.schema_version,
                )
                db.add(inv_row)
                db.flush()

                line_item_dicts: list[dict[str, Any]] = []
                for li_idx, li in enumerate(inv_schema.line_items):
                    li_loc = li.source_location.model_dump() if li.source_location else {}
                    db.add(
                        InvoiceLineItem(
                            invoice_id=inv_row.id,
                            line_index=li_idx,
                            description=li.description,
                            quantity=li.quantity,
                            unit_price=li.unit_price,
                            amount=li.amount,
                            source_location_json=li_loc,
                        )
                    )
                    line_item_dicts.append(
                        {
                            "description": li.description,
                            "quantity": li.quantity,
                            "unit_price": li.unit_price,
                            "amount": li.amount,
                            "source_location": li_loc,
                        }
                    )

                findings = validate_invoice_deterministic(
                    invoice_number=inv_row.invoice_number,
                    invoice_date=inv_row.invoice_date,
                    raw_invoice_date=inv_row.raw_invoice_date,
                    supplier_name=inv_row.supplier_name,
                    customer_name=inv_row.customer_name,
                    subtotal=inv_row.subtotal,
                    tax=inv_row.tax,
                    total=inv_row.total,
                    currency=inv_row.currency,
                    line_items=line_item_dicts,
                    field_evidence=field_ev_dict,
                    rounding_tolerance=settings.rounding_tolerance_decimal,
                    low_ocr_pages=low_ocr_pages,
                    prompt_injection_hits=injection_hits if rec_idx == 0 else None,
                )

                dup = detect_duplicate_candidates(
                    current_invoice_id=inv_row.id,
                    current_document_id=doc.id,
                    current_file_sha256=doc.sha256_checksum,
                    invoice_number=inv_row.invoice_number,
                    supplier_name=inv_row.supplier_name,
                    currency=inv_row.currency,
                    invoice_date=inv_row.invoice_date,
                    total=inv_row.total,
                    existing_records=existing_index,
                    rounding_tolerance=settings.rounding_tolerance_decimal,
                )
                inv_row.duplicate_status = dup.status
                inv_row.duplicate_evidence_json = dup.evidence

                if dup.status in ("confirmed_duplicate", "possible_duplicate"):
                    findings.append(
                        ValidationFinding(
                            invoice_id=inv_row.id,
                            rule_id="DUPLICATE_INVOICE_CANDIDATE",
                            severity="error" if dup.status == "confirmed_duplicate" else "warning",
                            status="needs_review",
                            field="invoice_number",
                            expected="unique invoice",
                            observed=inv_row.invoice_number,
                            difference=None,
                            message=(
                                f"Duplicate status: {dup.status}. "
                                f"Matched {len(dup.evidence)} existing record(s); human review required."
                            ),
                            source_references_json=dup.evidence,
                        )  # converted below
                    )

                review_reasons = list(inv_row.review_reasons_json or [])
                for f in findings:
                    if isinstance(f, ValidationFinding):
                        db.add(f)
                        review_reasons.append(f.message)
                    else:
                        db.add(
                            ValidationFinding(
                                invoice_id=inv_row.id,
                                rule_id=f.rule_id,
                                severity=f.severity,
                                status=f.status,
                                field=f.field,
                                expected=f.expected,
                                observed=f.observed,
                                difference=f.difference,
                                message=f.message,
                                source_references_json=f.source_references,
                            )
                        )
                        if f.severity in ("error", "warning") or f.status != "passed":
                            review_reasons.append(f.message)

                # Deduplicate review reasons preserving order
                dedup_reasons = list(dict.fromkeys(review_reasons))
                inv_row.review_reasons_json = dedup_reasons
                inv_row.requires_manual_review = bool(dedup_reasons)
                if inv_row.requires_manual_review:
                    any_needs_review = True

                # Append to existing_index so duplicates inside the same multi-row spreadsheet are also caught
                existing_index.append(
                    {
                        "invoice_id": inv_row.id,
                        "document_id": doc.id,
                        "filename": doc.original_filename,
                        "sha256_checksum": doc.sha256_checksum,
                        "invoice_number": inv_row.invoice_number,
                        "supplier_name": inv_row.supplier_name,
                        "currency": inv_row.currency,
                        "invoice_date": inv_row.invoice_date,
                        "total": inv_row.total,
                        "file_category_group": _category_group(doc.file_category),
                        "current_file_category_group": _category_group(doc.file_category),
                    }
                )

            stage_timings["validating_data"] = round((time.perf_counter() - t0) * 1000, 2)

            # Stage 5: Search Indexing (keyword + chunked semantic embeddings)
            t0 = _transition("indexing")
            chunk_count = 0
            try:
                chunk_count = index_document_chunks(db, doc)
            except Exception as idx_exc:
                # Preserve extracted records even if semantic indexing hits an error
                logger.warning("Search indexing warning for %s: %s", doc.id, type(idx_exc).__name__)
                doc.metadata_json = {**(doc.metadata_json or {}), "indexing_warning": "Semantic indexing skipped."}
            stage_timings["indexing"] = round((time.perf_counter() - t0) * 1000, 2)

            # Finalize status
            total_ms = round((time.perf_counter() - overall_start) * 1000, 2)
            final_status = "needs_review" if any_needs_review or len(extracted_list) == 0 else "completed"
            doc.status = final_status
            doc.review_status = "needs_review" if any_needs_review else "ready_for_approval"
            job.status = final_status
            job.current_stage = final_status
            job.stage_timings_ms = stage_timings
            job.total_duration_ms = total_ms
            job.completed_at = utcnow()

            attempt.status = final_status
            attempt.stage_reached = final_status
            attempt.duration_ms = total_ms
            attempt.model_version = last_model_version
            attempt.finished_at = utcnow()

            db.add(
                AuditEvent(
                    entity_type="document",
                    entity_id=doc.id,
                    event_type="processing_completed",
                    actor="pipeline_worker",
                    payload_json={
                        "job_id": job.id,
                        "attempt": job.attempt_count,
                        "final_status": final_status,
                        "invoice_count": len(extracted_list),
                        "chunk_count": chunk_count,
                        "total_duration_ms": total_ms,
                    },
                )
            )
            db.commit()
            return final_status

        except CorruptDocumentError as c_err:
            total_ms = round((time.perf_counter() - overall_start) * 1000, 2)
            stage_at_fail = job.current_stage
            doc.status = "failed"
            doc.review_status = "failed"
            doc.error_code = c_err.error_code
            doc.error_message = c_err.message
            job.status = "failed"
            job.error_stage = stage_at_fail
            job.error_code = c_err.error_code
            job.error_message = c_err.message
            job.stage_timings_ms = stage_timings
            job.total_duration_ms = total_ms
            job.completed_at = utcnow()
            attempt.status = "failed"
            attempt.duration_ms = total_ms
            attempt.error_code = c_err.error_code
            attempt.error_message = c_err.message
            attempt.finished_at = utcnow()
            db.add(
                AuditEvent(
                    entity_type="document",
                    entity_id=doc.id,
                    event_type="processing_failed",
                    actor="pipeline_worker",
                    payload_json={
                        "job_id": job.id,
                        "stage": stage_at_fail,
                        "error_code": c_err.error_code,
                        "message": c_err.message,
                    },
                )
            )
            db.commit()
            return "failed"

        except Exception as exc:
            total_ms = round((time.perf_counter() - overall_start) * 1000, 2)
            stage_at_fail = job.current_stage
            logger.exception("Unhandled pipeline failure for job %s at stage %s", job_id, stage_at_fail)
            safe_msg = f"Processing failed during {stage_at_fail} ({type(exc).__name__})."
            doc.status = "failed"
            doc.review_status = "failed"
            doc.error_code = "PROCESSING_ERROR"
            doc.error_message = safe_msg
            job.status = "failed"
            job.error_stage = stage_at_fail
            job.error_code = "PROCESSING_ERROR"
            job.error_message = safe_msg
            job.stage_timings_ms = stage_timings
            job.total_duration_ms = total_ms
            job.completed_at = utcnow()
            attempt.status = "failed"
            attempt.duration_ms = total_ms
            attempt.error_code = "PROCESSING_ERROR"
            attempt.error_message = safe_msg
            attempt.finished_at = utcnow()
            db.add(
                AuditEvent(
                    entity_type="document",
                    entity_id=doc.id,
                    event_type="processing_failed",
                    actor="pipeline_worker",
                    payload_json={
                        "job_id": job.id,
                        "stage": stage_at_fail,
                        "error_code": "PROCESSING_ERROR",
                    },
                )
            )
            db.commit()
            return "failed"
    finally:
        db.close()
