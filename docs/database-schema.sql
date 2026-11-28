-- CareOps AI — PostgreSQL 16 + pgvector Reference Schema
-- Note: SQLAlchemy ORM mirrors this schema and also runs on SQLite for local dev/testing.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(36) PRIMARY KEY,
    original_filename VARCHAR(255) NOT NULL,
    storage_key VARCHAR(255) NOT NULL UNIQUE,
    file_extension VARCHAR(16) NOT NULL,
    detected_mime VARCHAR(128) NOT NULL,
    file_category VARCHAR(32) NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256_checksum VARCHAR(64) NOT NULL,
    uploader VARCHAR(128) NOT NULL DEFAULT 'demo-reviewer',
    status VARCHAR(32) NOT NULL DEFAULT 'uploaded',
    review_status VARCHAR(32) NOT NULL DEFAULT 'pending',
    page_count INTEGER,
    sheet_count INTEGER,
    error_code VARCHAR(64),
    error_message TEXT,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_documents_sha256 ON documents (sha256_checksum);
CREATE INDEX IF NOT EXISTS ix_documents_status ON documents (status);
CREATE INDEX IF NOT EXISTS ix_documents_review_status ON documents (review_status);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idempotency_key VARCHAR(128) NOT NULL UNIQUE,
    status VARCHAR(32) NOT NULL DEFAULT 'queued',
    current_stage VARCHAR(32) NOT NULL DEFAULT 'queued',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    stage_timings_ms JSONB NOT NULL DEFAULT '{}'::jsonb,
    total_duration_ms DOUBLE PRECISION,
    error_stage VARCHAR(32),
    error_code VARCHAR(64),
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_processing_jobs_doc ON processing_jobs (document_id);

CREATE TABLE IF NOT EXISTS processing_attempts (
    id VARCHAR(36) PRIMARY KEY,
    job_id VARCHAR(36) NOT NULL REFERENCES processing_jobs(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL,
    status VARCHAR(32) NOT NULL,
    stage_reached VARCHAR(32) NOT NULL,
    duration_ms DOUBLE PRECISION,
    error_code VARCHAR(64),
    error_message TEXT,
    parser_version VARCHAR(64),
    ocr_engine VARCHAR(64),
    model_version VARCHAR(128),
    prompt_version VARCHAR(64),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS document_pages (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    extraction_method VARCHAR(32) NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    char_count INTEGER NOT NULL DEFAULT 0,
    ocr_confidence DOUBLE PRECISION,
    ocr_engine VARCHAR(64),
    low_confidence_flag BOOLEAN NOT NULL DEFAULT FALSE,
    warnings_json JSONB NOT NULL DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS document_sheets (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    sheet_name VARCHAR(128) NOT NULL,
    sheet_index INTEGER NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    header_row_index INTEGER,
    headers_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    sample_rows_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    warnings_json JSONB NOT NULL DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS extracted_evidence (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    source_type VARCHAR(32) NOT NULL,
    page_number INTEGER,
    sheet_name VARCHAR(128),
    row_number INTEGER,
    cell_ref VARCHAR(32),
    extraction_method VARCHAR(32) NOT NULL,
    confidence DOUBLE PRECISION,
    text TEXT NOT NULL,
    structured_row_json JSONB
);

CREATE TABLE IF NOT EXISTS invoices (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    record_index INTEGER NOT NULL DEFAULT 0,
    source_location_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    invoice_number VARCHAR(128),
    normalized_invoice_number VARCHAR(128),
    invoice_date DATE,
    raw_invoice_date VARCHAR(64),
    supplier_name VARCHAR(255),
    normalized_supplier_name VARCHAR(255),
    customer_name VARCHAR(255),
    subtotal NUMERIC(18, 4),
    tax NUMERIC(18, 4),
    total NUMERIC(18, 4),
    currency VARCHAR(16),
    raw_amounts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    field_evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    requires_manual_review BOOLEAN NOT NULL DEFAULT TRUE,
    review_reasons_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    review_status VARCHAR(32) NOT NULL DEFAULT 'pending_review',
    approved_by VARCHAR(128),
    approved_at TIMESTAMPTZ,
    review_note TEXT,
    extraction_provider VARCHAR(64) NOT NULL DEFAULT 'heuristic',
    extraction_model VARCHAR(128) NOT NULL DEFAULT 'heuristic_v1',
    prompt_version VARCHAR(64) NOT NULL DEFAULT 'careops_extract_v1.0',
    schema_version VARCHAR(64) NOT NULL DEFAULT 'invoice_v1.0',
    duplicate_status VARCHAR(32) NOT NULL DEFAULT 'no_match',
    duplicate_evidence_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_invoices_norm_lookup
    ON invoices (normalized_invoice_number, normalized_supplier_name, currency);

CREATE TABLE IF NOT EXISTS invoice_line_items (
    id VARCHAR(36) PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    line_index INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    quantity NUMERIC(18, 4),
    unit_price NUMERIC(18, 4),
    amount NUMERIC(18, 4),
    source_location_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS validation_findings (
    id VARCHAR(36) PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    rule_id VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    field VARCHAR(64),
    expected VARCHAR(255),
    observed VARCHAR(255),
    difference VARCHAR(255),
    message TEXT NOT NULL,
    source_references_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS reconciliation_runs (
    id VARCHAR(36) PRIMARY KEY,
    mode VARCHAR(32) NOT NULL,
    left_document_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    right_document_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'completed',
    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    tolerance NUMERIC(18, 4) NOT NULL DEFAULT 0.01,
    created_by VARCHAR(128) NOT NULL DEFAULT 'demo-reviewer',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS reconciliation_matches (
    id VARCHAR(36) PRIMARY KEY,
    run_id VARCHAR(36) NOT NULL REFERENCES reconciliation_runs(id) ON DELETE CASCADE,
    left_document_id VARCHAR(36),
    left_invoice_id VARCHAR(36),
    left_location_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    right_document_id VARCHAR(36),
    right_invoice_id VARCHAR(36),
    right_location_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    match_status VARCHAR(32) NOT NULL,
    match_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    match_basis VARCHAR(128) NOT NULL DEFAULT '',
    requires_review BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS reconciliation_field_results (
    id VARCHAR(36) PRIMARY KEY,
    match_id VARCHAR(36) NOT NULL REFERENCES reconciliation_matches(id) ON DELETE CASCADE,
    field_name VARCHAR(64) NOT NULL,
    left_value VARCHAR(255),
    right_value VARCHAR(255),
    status VARCHAR(32) NOT NULL,
    difference VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS manual_corrections (
    id VARCHAR(36) PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    field_name VARCHAR(64) NOT NULL,
    original_value TEXT,
    corrected_value TEXT,
    reason TEXT,
    actor VARCHAR(128) NOT NULL DEFAULT 'demo-reviewer',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id VARCHAR(36) PRIMARY KEY,
    entity_type VARCHAR(32) NOT NULL,
    entity_id VARCHAR(36) NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    actor VARCHAR(128) NOT NULL DEFAULT 'system',
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    source_location_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    text TEXT NOT NULL,
    embedding_model VARCHAR(64) NOT NULL DEFAULT 'local_hash_v1',
    embedding_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
