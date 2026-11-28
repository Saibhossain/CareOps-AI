# CareOps AI --- Full System Pipeline

## 1. End-to-end flow

``` mermaid
flowchart TD
    A[User uploads files] --> B[Upload API]
    B --> C[File validation and checksum]
    C -->|Invalid| X[Reject or quarantine with reason]
    C -->|Valid| D[Create document record and job]
    D --> E[Background queue]
    E --> F{File type}
    F -->|Digital PDF| G[Extract embedded text per page]
    F -->|Scanned PDF| H[Render pages and OCR]
    F -->|JPG PNG TIFF| H
    F -->|XLSX XLS| I[Parse every worksheet]
    F -->|CSV| J[Parse rows and columns]
    G --> K[Normalize evidence]
    H --> K
    I --> K
    J --> K
    K --> L{Invoice-like content?}
    L -->|Yes| M[LLM structured extraction]
    L -->|No or uncertain| N[Store parsed content and flag review]
    M --> O[Schema and type validation]
    O --> P[Deterministic financial validation]
    P --> Q[Duplicate candidate detection]
    Q --> R[Persist results and findings]
    N --> R
    R --> S[Keyword indexing]
    S --> T[Optional embedding/indexing]
    T --> U[UI review and search]
    U --> V[Human correction and approval]
    V --> W[Audit event and corrected record version]
    W --> Y[Optional reconciliation run]
```

## 2. Detailed stages

### Stage A --- Upload and admission control

Input: one or more files.

Actions: - validate extension and file signature; - enforce file size,
page count, image pixel count, and spreadsheet limits; - compute SHA-256
checksum; - generate a safe storage key; - save original bytes in
private storage; - create document row and job row; - return document
IDs and job IDs immediately.

Output: accepted documents with `queued` status, or per-file rejection
reasons.

### Stage B --- Classification

Determine the processing route from detected file type: - PDF; - raster
image; - Excel workbook; - CSV; - unsupported/corrupt.

Never execute macros or embedded active content.

### Stage C --- Extraction

PDF: 1. Open document safely. 2. Iterate every page. 3. Extract embedded
text. 4. Assess whether OCR is needed for each page. 5. OCR only pages
requiring it. 6. store page-level text and extraction method.

Image: 1. Validate dimensions. 2. Apply orientation/deskew only when
supported. 3. OCR. 4. store recognized text and confidence if available.

Excel: 1. Enumerate worksheets. 2. Inspect dimensions and candidate
headers. 3. Read values without executing formulas/macros. 4. retain
row/column/cell provenance. 5. convert relevant rows to candidate
transaction records.

CSV: 1. detect encoding and delimiter safely; 2. parse rows; 3. preserve
row numbers and headers; 4. record malformed rows.

Output: normalized evidence objects with document and source location.

### Stage D --- Invoice extraction

1.  Select relevant evidence and tables.
2.  send content to the LLM as untrusted data;
3.  request only schema-defined fields;
4.  parse structured response;
5.  validate data types;
6.  set absent/ambiguous fields to null;
7.  attach evidence references and review reasons;
8.  store model/provider/prompt/schema version.

Output: structured invoice candidate.

### Stage E --- Deterministic validation

Checks: - required field completeness; - numeric/date parsing; -
currency presence/consistency; - subtotal + tax = total within
configured tolerance; - line item sum checks when semantically
appropriate; - duplicate candidates; - suspicious or inconsistent
values.

Output: validation findings with rule IDs, severities, expected/observed
values, differences, and evidence.

### Stage F --- Reconciliation

For a PDF invoice and spreadsheet: 1. parse spreadsheet rows; 2.
normalize identifiers; 3. find exact invoice number candidates; 4. rank
secondary candidates using supplier/date/currency/amount; 5. compare
each field; 6. identify mismatches and missing fields; 7. flag ambiguous
matches for review; 8. persist the comparison and provenance.

Output: comparison result, not an automatic source correction.

### Stage G --- Persistence and indexing

Store: - original file metadata and private storage key; - extracted
text/evidence; - invoice records and line items; - validation
findings; - reconciliation runs; - job attempts and stage timings; -
corrections, approvals, and audit history.

Index: - keyword search over invoice metadata and text; - optional
vector embeddings with source metadata.

### Stage H --- Review

The reviewer sees original source and extracted result side by side.
They can correct values, review differences, approve, reject, or request
reprocessing. Each action is auditable.

### Stage I --- Measurement

Capture stage-level duration, status, error code, and retry count. Use a
labeled dataset to calculate extraction and reconciliation metrics. Do
not calculate accuracy from model confidence.

## 3. Suggested database entities

-   `documents`
-   `processing_jobs`
-   `processing_attempts`
-   `document_pages`
-   `document_sheets`
-   `extracted_evidence`
-   `invoices`
-   `invoice_line_items`
-   `validation_findings`
-   `reconciliation_runs`
-   `reconciliation_matches`
-   `reconciliation_field_results`
-   `manual_corrections`
-   `audit_events`
-   `document_chunks` (optional, for semantic search)

Use UUID primary keys, foreign keys, created/updated timestamps, and
indexes for frequently filtered fields. Store monetary values as
`NUMERIC` and dates as date/timestamp types while preserving raw text
when useful.

## 4. Suggested job states

`queued`, `validating_file`, `parsing`, `ocr`, `extracting`,
`validating_data`, `reconciling`, `indexing`, `needs_review`,
`completed`, `failed`, `cancelled`.

Store the current stage separately from final status if necessary. Track
attempt count and stage-level timings.

## 5. Failure handling

  -----------------------------------------------------------------------
  Failure                             Expected behavior
  ----------------------------------- -----------------------------------
  Unsupported format                  Reject with supported-format
                                      message

  Corrupt PDF                         Mark that file failed; continue
                                      batch

  OCR timeout                         Retry within limit, then flag

  LLM timeout                         Retry with backoff; do not create
                                      duplicate invoice

  Invalid LLM JSON                    Schema validation failure;
                                      retry/flag

  Missing invoice fields              Keep null and send to review

  Arithmetic mismatch                 Persist finding; do not modify
                                      values

  Ambiguous duplicate                 Possible duplicate; human review

  Spreadsheet parse issue             Preserve warning and valid rows
                                      where possible

  Search indexing failure             Preserve extracted record; retry
                                      indexing separately
  -----------------------------------------------------------------------

## 6. Acceptance test walkthrough

1.  Upload a digital PDF invoice.
2.  Upload a scanned PDF invoice.
3.  Upload a JPG/PNG invoice image.
4.  Upload a workbook with multiple sheets.
5.  Upload a CSV with transaction rows.
6.  Confirm all documents receive job IDs and statuses.
7.  Confirm extracted invoice JSON is stored.
8.  Confirm missing values remain null.
9.  Confirm arithmetic mismatch is flagged.
10. Confirm duplicate invoice candidate is found.
11. Reconcile PDF invoice with spreadsheet row.
12. Correct a field and verify audit history.
13. Search by invoice number and supplier.
14. Search by semantic query if vector search is implemented.
15. Reprocess a failed document.
16. Inspect metrics and test report.

## 7. Five-day priority

P0 (must work): uploads, all required parsers, OCR, extraction,
deterministic validation, persistence, core APIs, basic UI, tests.

P1 (important): PDF-to-Excel reconciliation, duplicate detection, manual
correction, processing status, keyword search.

P2 (enhancement): semantic search, advanced dashboard analytics,
object-storage adapter, role management, advanced matching.

Do not describe P1/P2 as complete until implemented and tested.
