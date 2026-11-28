# CareOps AI — Database Schema

The database uses 15 normalized entities with UUID primary keys, `NUMERIC(18, 4)` monetary columns (never binary floating-point), explicit foreign keys with cascade deletes, and JSONB provenance columns. See [database-schema.sql](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/docs/database-schema.sql) for executable PostgreSQL 16 + `pgvector` DDL.

## Entity-Relationship Diagram

```mermaid
erDiagram
    documents ||--o{ processing_jobs : triggers
    processing_jobs ||--o{ processing_attempts : tracks
    documents ||--o{ document_pages : contains
    documents ||--o{ document_sheets : contains
    documents ||--o{ extracted_evidence : yields
    documents ||--o{ invoices : extracts
    documents ||--o{ document_chunks : indexes
    invoices ||--o{ invoice_line_items : has
    invoices ||--o{ validation_findings : flags
    invoices ||--o{ manual_corrections : audits
    reconciliation_runs ||--o{ reconciliation_matches : produces
    reconciliation_matches ||--o{ reconciliation_field_results : compares
```

## Key Tables

- **`documents`**: Original filename (sanitized), server-generated `storage_key`, SHA-256 checksum, detected MIME, file category, size, pipeline status, review status, safe error code/message.
- **`processing_jobs` & `processing_attempts`**: Durable job state (`queued -> validating_file -> parsing -> ocr -> extracting -> validating_data -> indexing -> needs_review | completed | failed`), idempotency key, stage timings (ms), attempt count, parser/OCR/model/prompt versions.
- **`document_pages` & `document_sheets`**: Per-page extraction method (`digital_pdf`, `ocr_pdf`, `ocr_image`), OCR confidence & low-confidence flag; per-worksheet headers, row counts, sample rows, and parse warnings (merged cells, formulas, malformed CSV rows).
- **`extracted_evidence`**: Normalized evidence records retaining `page_number`, `sheet_name`, `row_number`, `cell_ref`, and verbatim text.
- **`invoices` & `invoice_line_items`**: Structured extracted fields, normalized lookup keys (`normalized_invoice_number`, `normalized_supplier_name`), `NUMERIC(18, 4)` financial columns, raw printed strings, per-field source evidence JSON, duplicate status/evidence, model/prompt/schema versions, and human approval state.
- **`validation_findings`**: Pure deterministic validation output (`rule_id`, `severity`, `status`, `field`, `expected`, `observed`, `difference`, `message`, `source_references_json`).
- **`reconciliation_runs`, `reconciliation_matches`, `reconciliation_field_results`**: Persistent PDF↔Excel/CSV and PDF↔PDF comparison runs retaining both source document IDs, exact page/sheet/row/cell locations, deterministic match scores, and field-by-field deltas.
- **`manual_corrections` & `audit_events`**: Immutable human correction ledger (original value, corrected value, reason, actor, timestamp) and system/reviewer audit log.
- **`document_chunks`**: Overlapping text passages tagged with source location and dense embeddings (`embedding_model`, `embedding_json`) for semantic and hybrid search.
