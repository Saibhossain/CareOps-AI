"""REST API endpoints for CareOps AI."""

from __future__ import annotations

import statistics
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import sanitize_filename, verify_api_auth
from app.core.storage import get_storage
from app.models.entities import (
    AuditEvent,
    Document,
    Invoice,
    ManualCorrection,
    ProcessingJob,
    ReconciliationFieldResult,
    ReconciliationMatch,
    ReconciliationRun,
    ValidationFinding,
    utcnow,
)
from app.schemas.api import (
    ApprovalRequest,
    AuditEventOut,
    CorrectionOut,
    CorrectionRequest,
    DocumentPageOut,
    DocumentSheetOut,
    DocumentSummaryOut,
    InvoiceOut,
    JobOut,
    LineItemOut,
    ProcessingAttemptOut,
    ReconciliationFieldOut,
    ReconciliationMatchOut,
    ReconciliationRunOut,
    ReconciliationRunRequest,
    SearchResponse,
    UploadAcceptedItem,
    UploadRejectedItem,
    UploadResponse,
    ValidationFindingOut,
)
from app.services.extraction.normalizers import (
    detect_currency,
    normalize_invoice_number,
    normalize_party_name,
    parse_date_safe,
    parse_decimal_safe,
)
from app.services.ingestion.classifier import FileValidationError, classify_and_validate_upload
from app.services.ingestion.ocr_engine import check_ocr_availability
from app.services.reconciliation.reconciler import ComparableInvoice, reconcile_invoice_sets
from app.services.search.search_service import search_documents
from app.services.validation.validator import validate_invoice_deterministic
from app.workers.queue import enqueue_processing_job

router = APIRouter()


def _fmt_dec(val: Optional[Decimal]) -> Optional[str]:
    if val is None:
        return None
    return f"{val.quantize(Decimal('0.01'))}"


def _serialize_invoice(inv: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id,
        document_id=inv.document_id,
        record_index=inv.record_index,
        source_location_json=inv.source_location_json or {},
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        raw_invoice_date=inv.raw_invoice_date,
        supplier_name=inv.supplier_name,
        customer_name=inv.customer_name,
        subtotal=_fmt_dec(inv.subtotal),
        tax=_fmt_dec(inv.tax),
        total=_fmt_dec(inv.total),
        currency=inv.currency,
        raw_amounts_json=inv.raw_amounts_json or {},
        field_evidence_json=inv.field_evidence_json or {},
        requires_manual_review=inv.requires_manual_review,
        review_reasons_json=inv.review_reasons_json or [],
        review_status=inv.review_status,
        approved_by=inv.approved_by,
        approved_at=inv.approved_at,
        review_note=inv.review_note,
        extraction_provider=inv.extraction_provider,
        extraction_model=inv.extraction_model,
        prompt_version=inv.prompt_version,
        schema_version=inv.schema_version,
        duplicate_status=inv.duplicate_status,
        duplicate_evidence_json=inv.duplicate_evidence_json or [],
        line_items=[
            LineItemOut(
                id=li.id,
                line_index=li.line_index,
                description=li.description,
                quantity=str(li.quantity) if li.quantity is not None else None,
                unit_price=_fmt_dec(li.unit_price),
                amount=_fmt_dec(li.amount),
                source_location_json=li.source_location_json or {},
            )
            for li in sorted(inv.line_items, key=lambda x: x.line_index)
        ],
        findings=[ValidationFindingOut.model_validate(f) for f in inv.findings],
        corrections=[
            CorrectionOut.model_validate(c)
            for c in sorted(inv.corrections, key=lambda x: x.created_at, reverse=True)
        ],
    )


def _serialize_reconciliation_run(run: ReconciliationRun) -> ReconciliationRunOut:
    return ReconciliationRunOut(
        id=run.id,
        mode=run.mode,
        left_document_ids=run.left_document_ids_json or [],
        right_document_ids=run.right_document_ids_json or [],
        status=run.status,
        tolerance=_fmt_dec(run.tolerance) or "0.01",
        summary=run.summary_json or {},
        created_by=run.created_by,
        created_at=run.created_at,
        matches=[
            ReconciliationMatchOut(
                id=m.id,
                left_document_id=m.left_document_id,
                left_invoice_id=m.left_invoice_id,
                left_location_json=m.left_location_json or {},
                right_document_id=m.right_document_id,
                right_invoice_id=m.right_invoice_id,
                right_location_json=m.right_location_json or {},
                match_status=m.match_status,
                match_score=m.match_score,
                match_basis=m.match_basis,
                requires_review=m.requires_review,
                field_results=[
                    ReconciliationFieldOut(
                        field_name=fr.field_name,
                        left_value=fr.left_value,
                        right_value=fr.right_value,
                        status=fr.status,
                        difference=fr.difference,
                    )
                    for fr in m.field_results
                ],
            )
            for m in run.matches
        ],
    )


@router.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return service, database, OCR, queue, and extraction provider health."""
    settings = get_settings()
    db_ok = True
    try:
        db.execute(select(func.count(Document.id)))
    except Exception:
        db_ok = False

    active_provider = settings.extraction_provider
    if active_provider == "auto":
        if settings.openai_api_key.strip():
            active_provider = f"openai ({settings.openai_model})"
        elif settings.gemini_api_key.strip():
            active_provider = f"gemini ({settings.gemini_model})"
        else:
            active_provider = "heuristic_v1 (local deterministic baseline)"

    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "database": "connected" if db_ok else "error",
        "queue_backend": settings.queue_backend,
        "ocr": check_ocr_availability(),
        "extraction_provider": active_provider,
        "auth_enforced": bool(settings.api_auth_token.strip()),
    }


@router.post("/documents", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED, tags=["Documents"])
async def upload_documents(
    files: list[UploadFile] = File(...),
    sync: bool = Query(default=False, description="Run processing synchronously (primarily for scripts/tests)."),
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_auth),
) -> UploadResponse:
    """Upload one or more documents (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV).

    Performs magic-byte validation, SHA-256 checksum calculation, private storage persistence,
    and enqueues asynchronous processing jobs. Invalid files are rejected per-file without failing the batch.
    """
    storage = get_storage()
    settings = get_settings()
    accepted: list[UploadAcceptedItem] = []
    rejected: list[UploadRejectedItem] = []

    for upload in files:
        safe_name = sanitize_filename(upload.filename)
        try:
            raw_bytes = await upload.read()
            classification = classify_and_validate_upload(safe_name, raw_bytes)
        except FileValidationError as err:
            rejected.append(
                UploadRejectedItem(filename=safe_name, error_code=err.error_code, message=err.message)
            )
            continue

        storage_key, sha256 = storage.save_bytes(raw_bytes, classification.extension)

        # Check if an identical file checksum was previously uploaded
        existing_same = db.execute(
            select(Document.id).where(Document.sha256_checksum == sha256).limit(1)
        ).scalar_one_or_none()

        doc = Document(
            original_filename=safe_name,
            storage_key=storage_key,
            file_extension=classification.extension,
            detected_mime=classification.detected_mime,
            file_category=classification.file_category,
            file_size_bytes=len(raw_bytes),
            sha256_checksum=sha256,
            uploader=actor,
            status="queued",
            review_status="pending",
            metadata_json={"admission_warnings": classification.warnings},
        )
        db.add(doc)
        db.flush()

        job = ProcessingJob(
            document_id=doc.id,
            idempotency_key=f"{doc.id}:attempt:1:{uuid.uuid4().hex[:8]}",
            status="queued",
            current_stage="queued",
            max_attempts=settings.max_job_retries,
        )
        db.add(job)
        db.add(
            AuditEvent(
                entity_type="document",
                entity_id=doc.id,
                event_type="document_uploaded",
                actor=actor,
                payload_json={
                    "filename": safe_name,
                    "file_category": classification.file_category,
                    "file_size_bytes": len(raw_bytes),
                    "sha256_prefix": sha256[:12],
                    "duplicate_file_of": existing_same,
                },
            )
        )
        db.commit()

        enqueue_processing_job(job.id, sync=sync)
        db.refresh(doc)

        accepted.append(
            UploadAcceptedItem(
                document_id=doc.id,
                job_id=job.id,
                filename=safe_name,
                file_category=classification.file_category,
                status=doc.status,
                duplicate_file_of=existing_same,
            )
        )

    return UploadResponse(accepted=accepted, rejected=rejected)


@router.get("/documents", tags=["Documents"])
def list_documents(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    review_status: Optional[str] = Query(default=None),
    file_category: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """List and filter uploaded documents with pagination."""
    stmt = select(Document).options(
        selectinload(Document.jobs),
        selectinload(Document.invoices).selectinload(Invoice.findings),
    )
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if review_status:
        stmt = stmt.where(Document.review_status == review_status)
    if file_category:
        stmt = stmt.where(Document.file_category == file_category)
    if q:
        stmt = stmt.where(Document.original_filename.ilike(f"%{q.strip()}%"))

    all_docs = db.execute(stmt.order_by(desc(Document.created_at))).scalars().all()
    total = len(all_docs)
    paged = all_docs[(page - 1) * page_size : page * page_size]

    items: list[DocumentSummaryOut] = []
    for d in paged:
        latest_job = sorted(d.jobs, key=lambda j: j.created_at, reverse=True)[0] if d.jobs else None
        err_count = sum(
            1 for inv in d.invoices for f in inv.findings if f.severity == "error" or f.status == "failed"
        )
        items.append(
            DocumentSummaryOut(
                id=d.id,
                original_filename=d.original_filename,
                file_extension=d.file_extension,
                detected_mime=d.detected_mime,
                file_category=d.file_category,
                file_size_bytes=d.file_size_bytes,
                sha256_checksum=d.sha256_checksum,
                uploader=d.uploader,
                status=d.status,
                review_status=d.review_status,
                page_count=d.page_count,
                sheet_count=d.sheet_count,
                error_code=d.error_code,
                error_message=d.error_message,
                latest_job_id=latest_job.id if latest_job else None,
                invoice_count=len(d.invoices),
                finding_error_count=err_count,
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
        )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [item.model_dump() for item in items],
    }


@router.get("/documents/{document_id}", tags=["Documents"])
def get_document_detail(
    document_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """Return full document metadata, parsed pages/sheets, latest job, and audit events."""
    doc = db.execute(
        select(Document)
        .where(Document.id == document_id)
        .options(
            selectinload(Document.pages),
            selectinload(Document.sheets),
            selectinload(Document.jobs).selectinload(ProcessingJob.attempts),
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Document not found."})

    latest_job = sorted(doc.jobs, key=lambda j: j.created_at, reverse=True)[0] if doc.jobs else None
    audits = db.execute(
        select(AuditEvent)
        .where(AuditEvent.entity_id == doc.id)
        .order_by(desc(AuditEvent.created_at))
        .limit(50)
    ).scalars().all()

    return {
        "document": {
            "id": doc.id,
            "original_filename": doc.original_filename,
            "file_extension": doc.file_extension,
            "detected_mime": doc.detected_mime,
            "file_category": doc.file_category,
            "file_size_bytes": doc.file_size_bytes,
            "sha256_checksum": doc.sha256_checksum,
            "uploader": doc.uploader,
            "status": doc.status,
            "review_status": doc.review_status,
            "page_count": doc.page_count,
            "sheet_count": doc.sheet_count,
            "error_code": doc.error_code,
            "error_message": doc.error_message,
            "metadata": doc.metadata_json or {},
            "created_at": doc.created_at,
            "updated_at": doc.updated_at,
        },
        "pages": [
            DocumentPageOut(
                page_number=p.page_number,
                extraction_method=p.extraction_method,
                char_count=p.char_count,
                ocr_confidence=p.ocr_confidence,
                ocr_engine=p.ocr_engine,
                low_confidence_flag=p.low_confidence_flag,
                warnings_json=p.warnings_json or [],
                text_preview=p.text[:1500],
            ).model_dump()
            for p in sorted(doc.pages, key=lambda x: x.page_number)
        ],
        "sheets": [
            DocumentSheetOut.model_validate(s).model_dump()
            for s in sorted(doc.sheets, key=lambda x: x.sheet_index)
        ],
        "latest_job": JobOut(
            id=latest_job.id,
            document_id=latest_job.document_id,
            status=latest_job.status,
            current_stage=latest_job.current_stage,
            attempt_count=latest_job.attempt_count,
            max_attempts=latest_job.max_attempts,
            stage_timings_ms=latest_job.stage_timings_ms or {},
            total_duration_ms=latest_job.total_duration_ms,
            error_stage=latest_job.error_stage,
            error_code=latest_job.error_code,
            error_message=latest_job.error_message,
            started_at=latest_job.started_at,
            completed_at=latest_job.completed_at,
            created_at=latest_job.created_at,
            attempts=[ProcessingAttemptOut.model_validate(a) for a in latest_job.attempts],
        ).model_dump()
        if latest_job
        else None,
        "audit_events": [AuditEventOut.model_validate(a).model_dump() for a in audits],
    }


@router.get("/documents/{document_id}/file", tags=["Documents"])
def download_document_file(
    document_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> FileResponse:
    """Safely stream the original uploaded file for side-by-side preview or download."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Document not found."})
    storage = get_storage()
    path = storage.get_local_path(doc.storage_key)
    if not path.exists():
        raise HTTPException(status_code=404, detail={"error_code": "FILE_MISSING", "message": "Stored file not found."})

    inline_types = {"application/pdf", "image/jpeg", "image/png"}
    disposition = "inline" if doc.detected_mime in inline_types else "attachment"
    return FileResponse(
        path=str(path),
        media_type=doc.detected_mime,
        headers={
            "Content-Disposition": f'{disposition}; filename="{doc.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{document_id}/result", tags=["Documents"])
def get_document_result(
    document_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """Return structured extracted invoices, line items, evidence, validation findings, and corrections."""
    doc = db.execute(
        select(Document)
        .where(Document.id == document_id)
        .options(
            selectinload(Document.invoices).selectinload(Invoice.line_items),
            selectinload(Document.invoices).selectinload(Invoice.findings),
            selectinload(Document.invoices).selectinload(Invoice.corrections),
            selectinload(Document.pages),
            selectinload(Document.sheets),
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Document not found."})

    invoices = sorted(doc.invoices, key=lambda x: x.record_index)
    return {
        "document_id": doc.id,
        "original_filename": doc.original_filename,
        "file_category": doc.file_category,
        "status": doc.status,
        "review_status": doc.review_status,
        "error_code": doc.error_code,
        "error_message": doc.error_message,
        "invoices": [_serialize_invoice(inv).model_dump() for inv in invoices],
        "page_count": doc.page_count,
        "sheet_count": doc.sheet_count,
    }


@router.get("/jobs", tags=["Jobs"])
def list_jobs(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """List background processing jobs."""
    stmt = select(ProcessingJob).options(selectinload(ProcessingJob.attempts))
    if status_filter:
        stmt = stmt.where(ProcessingJob.status == status_filter)
    jobs = db.execute(stmt.order_by(desc(ProcessingJob.created_at))).scalars().all()
    total = len(jobs)
    paged = jobs[(page - 1) * page_size : page * page_size]

    doc_ids = [j.document_id for j in paged]
    doc_names = {}
    if doc_ids:
        for d_id, fname in db.execute(select(Document.id, Document.original_filename).where(Document.id.in_(doc_ids))).all():
            doc_names[d_id] = fname

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                **JobOut(
                    id=j.id,
                    document_id=j.document_id,
                    status=j.status,
                    current_stage=j.current_stage,
                    attempt_count=j.attempt_count,
                    max_attempts=j.max_attempts,
                    stage_timings_ms=j.stage_timings_ms or {},
                    total_duration_ms=j.total_duration_ms,
                    error_stage=j.error_stage,
                    error_code=j.error_code,
                    error_message=j.error_message,
                    started_at=j.started_at,
                    completed_at=j.completed_at,
                    created_at=j.created_at,
                    attempts=[ProcessingAttemptOut.model_validate(a) for a in j.attempts],
                ).model_dump(),
                "original_filename": doc_names.get(j.document_id, ""),
            }
            for j in paged
        ],
    }


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["Jobs"])
def get_job_status(
    job_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> JobOut:
    """Inspect a processing job's stage progress, timings, attempts, and safe error details."""
    job = db.execute(
        select(ProcessingJob)
        .where(ProcessingJob.id == job_id)
        .options(selectinload(ProcessingJob.attempts))
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Job not found."})
    return JobOut(
        id=job.id,
        document_id=job.document_id,
        status=job.status,
        current_stage=job.current_stage,
        attempt_count=job.attempt_count,
        max_attempts=job.max_attempts,
        stage_timings_ms=job.stage_timings_ms or {},
        total_duration_ms=job.total_duration_ms,
        error_stage=job.error_stage,
        error_code=job.error_code,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
        attempts=[ProcessingAttemptOut.model_validate(a) for a in job.attempts],
    )


@router.post("/documents/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED, tags=["Jobs"])
def reprocess_document(
    document_id: str,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """Reprocess a failed or existing document by creating a new job attempt while preserving audit history."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Document not found."})

    settings = get_settings()
    job = ProcessingJob(
        document_id=doc.id,
        idempotency_key=f"{doc.id}:reprocess:{uuid.uuid4().hex}",
        status="queued",
        current_stage="queued",
        max_attempts=settings.max_job_retries,
    )
    doc.status = "queued"
    doc.error_code = None
    doc.error_message = None
    db.add(job)
    db.add(
        AuditEvent(
            entity_type="document",
            entity_id=doc.id,
            event_type="reprocess_requested",
            actor=actor,
            payload_json={"new_job_id": job.id},
        )
    )
    db.commit()

    enqueue_processing_job(job.id, sync=sync)
    db.refresh(job)
    return {
        "document_id": doc.id,
        "job_id": job.id,
        "status": job.status,
        "message": "Document queued for reprocessing.",
    }


@router.post("/invoices/{invoice_id}/corrections", response_model=InvoiceOut, tags=["Review"])
def submit_invoice_corrections(
    invoice_id: str,
    payload: CorrectionRequest,
    db: Session = Depends(get_db),
    auth_actor: str = Depends(verify_api_auth),
) -> InvoiceOut:
    """Apply human field corrections, preserve full correction history, and re-run deterministic validation."""
    inv = db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.findings),
            selectinload(Invoice.corrections),
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Invoice not found."})

    actor = payload.actor or auth_actor
    settings = get_settings()

    for item in payload.corrections:
        fname = item.field_name
        orig_val = getattr(inv, fname)
        orig_str = (
            orig_val.isoformat()
            if isinstance(orig_val, date)
            else (_fmt_dec(orig_val) if isinstance(orig_val, Decimal) else (str(orig_val) if orig_val is not None else None))
        )

        new_val_raw = item.corrected_value.strip() if item.corrected_value is not None else None
        if new_val_raw == "":
            new_val_raw = None

        if fname in ("subtotal", "tax", "total"):
            dec = parse_decimal_safe(new_val_raw) if new_val_raw is not None else None
            if new_val_raw is not None and dec is None:
                raise HTTPException(
                    status_code=422,
                    detail={"error_code": "INVALID_AMOUNT", "message": f"Invalid decimal amount for {fname}."},
                )
            setattr(inv, fname, dec)
        elif fname == "invoice_date":
            dt = parse_date_safe(new_val_raw) if new_val_raw is not None else None
            if new_val_raw is not None and dt is None:
                raise HTTPException(
                    status_code=422,
                    detail={"error_code": "INVALID_DATE", "message": "Invalid date format; use YYYY-MM-DD."},
                )
            inv.invoice_date = dt
            inv.raw_invoice_date = new_val_raw
        elif fname == "invoice_number":
            inv.invoice_number = new_val_raw
            inv.normalized_invoice_number = normalize_invoice_number(new_val_raw)
        elif fname == "supplier_name":
            inv.supplier_name = new_val_raw
            inv.normalized_supplier_name = normalize_party_name(new_val_raw)
        elif fname == "currency":
            inv.currency = detect_currency(new_val_raw, "") if new_val_raw else None
        else:
            setattr(inv, fname, new_val_raw)

        db.add(
            ManualCorrection(
                invoice_id=inv.id,
                field_name=fname,
                original_value=orig_str,
                corrected_value=new_val_raw,
                reason=item.reason,
                actor=actor,
            )
        )

    # Re-run deterministic validation on updated values (preserving duplicate findings if still relevant)
    existing_dup_findings = [f for f in inv.findings if f.rule_id == "DUPLICATE_INVOICE_CANDIDATE"]
    db.query(ValidationFinding).filter(
        ValidationFinding.invoice_id == inv.id,
        ValidationFinding.rule_id != "DUPLICATE_INVOICE_CANDIDATE",
    ).delete()

    line_item_dicts = [
        {
            "description": li.description,
            "quantity": li.quantity,
            "unit_price": li.unit_price,
            "amount": li.amount,
            "source_location": li.source_location_json or {},
        }
        for li in inv.line_items
    ]
    new_findings = validate_invoice_deterministic(
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        raw_invoice_date=inv.raw_invoice_date,
        supplier_name=inv.supplier_name,
        customer_name=inv.customer_name,
        subtotal=inv.subtotal,
        tax=inv.tax,
        total=inv.total,
        currency=inv.currency,
        line_items=line_item_dicts,
        field_evidence=inv.field_evidence_json or {},
        rounding_tolerance=settings.rounding_tolerance_decimal,
    )

    reasons: list[str] = [df.message for df in existing_dup_findings]
    for f in new_findings:
        db.add(
            ValidationFinding(
                invoice_id=inv.id,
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
        if f.severity in ("error", "warning"):
            reasons.append(f.message)

    inv.review_reasons_json = list(dict.fromkeys(reasons))
    inv.requires_manual_review = bool(inv.review_reasons_json)
    inv.review_status = "pending_review"

    db.add(
        AuditEvent(
            entity_type="invoice",
            entity_id=inv.id,
            event_type="manual_correction_submitted",
            actor=actor,
            payload_json={
                "fields": [c.field_name for c in payload.corrections],
                "remaining_finding_count": len(new_findings) + len(existing_dup_findings),
            },
        )
    )
    db.add(
        AuditEvent(
            entity_type="document",
            entity_id=inv.document_id,
            event_type="invoice_corrected",
            actor=actor,
            payload_json={"invoice_id": inv.id, "fields": [c.field_name for c in payload.corrections]},
        )
    )
    db.commit()
    db.expire_all()

    # Reload with fresh relations
    refreshed = db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.findings),
            selectinload(Invoice.corrections),
        )
    ).scalar_one()
    return _serialize_invoice(refreshed)


@router.post("/invoices/{invoice_id}/approve", response_model=InvoiceOut, tags=["Review"])
def approve_or_reject_invoice(
    invoice_id: str,
    payload: ApprovalRequest,
    db: Session = Depends(get_db),
    auth_actor: str = Depends(verify_api_auth),
) -> InvoiceOut:
    """Record explicit human approval or rejection without erasing historical validation warnings."""
    inv = db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.findings),
            selectinload(Invoice.corrections),
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message": "Invoice not found."})

    actor = payload.actor or auth_actor
    inv.review_status = payload.decision
    inv.approved_by = actor
    inv.approved_at = utcnow()
    inv.review_note = payload.note
    if payload.decision == "approved":
        inv.requires_manual_review = False

    # Update parent document review_status based on all child invoices
    doc = db.get(Document, inv.document_id)
    if doc:
        sibling_statuses = db.execute(
            select(Invoice.review_status).where(Invoice.document_id == doc.id)
        ).scalars().all()
        if all(s == "approved" for s in sibling_statuses):
            doc.review_status = "approved"
            doc.status = "completed"
        elif any(s == "rejected" for s in sibling_statuses):
            doc.review_status = "rejected"
        else:
            doc.review_status = "needs_review"

    db.add(
        AuditEvent(
            entity_type="invoice",
            entity_id=inv.id,
            event_type=f"invoice_{payload.decision}",
            actor=actor,
            payload_json={"note": payload.note, "preserved_findings": len(inv.findings)},
        )
    )
    db.add(
        AuditEvent(
            entity_type="document",
            entity_id=inv.document_id,
            event_type=f"invoice_{payload.decision}",
            actor=actor,
            payload_json={"invoice_id": inv.id, "note": payload.note},
        )
    )
    db.commit()
    db.refresh(inv)
    return _serialize_invoice(inv)


@router.post("/reconciliation-runs", response_model=ReconciliationRunOut, status_code=status.HTTP_201_CREATED, tags=["Reconciliation"])
def create_reconciliation_run(
    payload: ReconciliationRunRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_auth),
) -> ReconciliationRunOut:
    """Compare PDF invoices against spreadsheet rows or compare two sets of documents deterministically."""
    settings = get_settings()
    tolerance = payload.tolerance if payload.tolerance is not None else settings.rounding_tolerance_decimal

    def _load_comparable(doc_ids: list[str]) -> list[ComparableInvoice]:
        rows = db.execute(
            select(Invoice, Document)
            .join(Document, Invoice.document_id == Document.id)
            .where(Invoice.document_id.in_(doc_ids))
        ).all()
        return [
            ComparableInvoice(
                document_id=doc.id,
                invoice_id=inv.id,
                filename=doc.original_filename,
                source_location={**(inv.source_location_json or {}), "filename": doc.original_filename},
                invoice_number=inv.invoice_number,
                invoice_date=inv.invoice_date,
                supplier_name=inv.supplier_name,
                customer_name=inv.customer_name,
                subtotal=inv.subtotal,
                tax=inv.tax,
                total=inv.total,
                currency=inv.currency,
            )
            for inv, doc in rows
        ]

    left_records = _load_comparable(payload.left_document_ids)
    right_records = _load_comparable(payload.right_document_ids)

    match_comparisons, summary = reconcile_invoice_sets(left_records, right_records, tolerance=tolerance)

    run = ReconciliationRun(
        mode=payload.mode,
        left_document_ids_json=payload.left_document_ids,
        right_document_ids_json=payload.right_document_ids,
        status="completed",
        summary_json=summary,
        tolerance=tolerance,
        created_by=actor,
    )
    db.add(run)
    db.flush()

    for mc in match_comparisons:
        m_row = ReconciliationMatch(
            run_id=run.id,
            left_document_id=mc.left.document_id if mc.left else None,
            left_invoice_id=mc.left.invoice_id if mc.left else None,
            left_location_json=mc.left.source_location if mc.left else {},
            right_document_id=mc.right.document_id if mc.right else None,
            right_invoice_id=mc.right.invoice_id if mc.right else None,
            right_location_json=mc.right.source_location if mc.right else {},
            match_status=mc.match_status,
            match_score=mc.match_score,
            match_basis=mc.match_basis,
            requires_review=mc.requires_review,
        )
        db.add(m_row)
        db.flush()
        for fr in mc.field_results:
            db.add(
                ReconciliationFieldResult(
                    match_id=m_row.id,
                    field_name=fr.field_name,
                    left_value=fr.left_value,
                    right_value=fr.right_value,
                    status=fr.status,
                    difference=fr.difference,
                )
            )

    db.add(
        AuditEvent(
            entity_type="reconciliation_run",
            entity_id=run.id,
            event_type="reconciliation_completed",
            actor=actor,
            payload_json={"mode": payload.mode, "summary": summary},
        )
    )
    db.commit()

    loaded = db.execute(
        select(ReconciliationRun)
        .where(ReconciliationRun.id == run.id)
        .options(selectinload(ReconciliationRun.matches).selectinload(ReconciliationMatch.field_results))
    ).scalar_one()
    return _serialize_reconciliation_run(loaded)


@router.get("/reconciliation-runs", tags=["Reconciliation"])
def list_reconciliation_runs(
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> list[dict[str, Any]]:
    runs = db.execute(
        select(ReconciliationRun)
        .options(selectinload(ReconciliationRun.matches).selectinload(ReconciliationMatch.field_results))
        .order_by(desc(ReconciliationRun.created_at))
        .limit(50)
    ).scalars().all()
    return [_serialize_reconciliation_run(r).model_dump() for r in runs]


@router.get("/reconciliation-runs/{run_id}", response_model=ReconciliationRunOut, tags=["Reconciliation"])
def get_reconciliation_run(
    run_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> ReconciliationRunOut:
    run = db.execute(
        select(ReconciliationRun)
        .where(ReconciliationRun.id == run_id)
        .options(selectinload(ReconciliationRun.matches).selectinload(ReconciliationMatch.field_results))
    ).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=404, detail={"error_code": "NOT_FOUND", "message": "Reconciliation run not found."}
        )
    return _serialize_reconciliation_run(run)


@router.get("/search", response_model=SearchResponse, tags=["Search"])
def search_endpoint(
    q: Optional[str] = Query(default=None, description="Keyword or semantic search query"),
    mode: str = Query(default="keyword", pattern="^(keyword|semantic|hybrid)$"),
    supplier: Optional[str] = Query(default=None),
    invoice_number: Optional[str] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    amount_min: Optional[Decimal] = Query(default=None),
    amount_max: Optional[Decimal] = Query(default=None),
    currency: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    review_status: Optional[str] = Query(default=None),
    file_category: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> SearchResponse:
    """Search processed documents and invoices via keyword filtering or semantic passage retrieval."""
    return search_documents(
        db,
        q=q,
        mode=mode,
        supplier=supplier,
        invoice_number=invoice_number,
        date_from=date_from,
        date_to=date_to,
        amount_min=amount_min,
        amount_max=amount_max,
        currency=currency,
        status=status_filter,
        review_status=review_status,
        file_category=file_category,
        page=page,
        page_size=page_size,
    )


@router.get("/dashboard/summary", tags=["Dashboard"])
def dashboard_summary(
    db: Session = Depends(get_db),
    _actor: str = Depends(verify_api_auth),
) -> dict[str, Any]:
    """Operational metrics for the CareOps AI review dashboard."""
    docs = db.execute(select(Document).order_by(desc(Document.created_at))).scalars().all()
    invoices = db.execute(select(Invoice)).scalars().all()
    findings = db.execute(select(ValidationFinding)).scalars().all()
    jobs = db.execute(select(ProcessingJob).where(ProcessingJob.total_duration_ms.is_not(None))).scalars().all()
    recon_count = db.execute(select(func.count(ReconciliationRun.id))).scalar_one()

    status_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    for d in docs:
        status_counts[d.status] = status_counts.get(d.status, 0) + 1
        category_counts[d.file_category] = category_counts.get(d.file_category, 0) + 1

    durations = [j.total_duration_ms for j in jobs if j.total_duration_ms is not None]
    median_ms = round(statistics.median(durations), 2) if durations else None

    recent_failures = [
        {
            "document_id": d.id,
            "original_filename": d.original_filename,
            "error_code": d.error_code,
            "error_message": d.error_message,
            "created_at": d.created_at,
        }
        for d in docs
        if d.status == "failed"
    ][:8]

    review_queue = [
        {
            "document_id": d.id,
            "original_filename": d.original_filename,
            "file_category": d.file_category,
            "status": d.status,
            "review_status": d.review_status,
            "created_at": d.created_at,
        }
        for d in docs
        if d.status == "needs_review" or d.review_status == "needs_review"
    ][:10]

    return {
        "total_documents": len(docs),
        "total_invoices": len(invoices),
        "needs_review_count": sum(1 for inv in invoices if inv.requires_manual_review and inv.review_status == "pending_review"),
        "approved_invoices": sum(1 for inv in invoices if inv.review_status == "approved"),
        "failed_documents": status_counts.get("failed", 0),
        "validation_error_count": sum(1 for f in findings if f.severity == "error"),
        "duplicate_candidates": sum(1 for inv in invoices if inv.duplicate_status != "no_match"),
        "reconciliation_runs": recon_count,
        "median_processing_ms": median_ms,
        "status_breakdown": status_counts,
        "category_breakdown": category_counts,
        "review_queue": review_queue,
        "recent_failures": recent_failures,
    }
