# CareOps AI — Processing Pipeline Reference

This document summarizes the implemented end-to-end pipeline in `backend/app/workers/pipeline.py`.

## State Machine

```text
uploaded
  -> queued
  -> validating_file
  -> parsing
  -> ocr (automatically entered for scanned/low-text PDF pages and raster images)
  -> extracting
  -> validating_data
  -> indexing
  -> needs_review | completed
```

Any stage may transition to `failed` with `error_stage`, `error_code`, and a client-safe `error_message` while preserving full `ProcessingAttempt` and `AuditEvent` history.

## Stage Responsibilities & Source Files

1. **Admission Control** ([classifier.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/ingestion/classifier.py)): Magic-byte signature inspection, extension cross-check, size/page/pixel/sheet limits, VBA macro rejection, SHA-256 checksum, private UUID storage ([storage.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/core/storage.py)).
2. **Multi-Format Parsing & OCR** ([pdf_parser.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/ingestion/pdf_parser.py), [image_parser.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/ingestion/image_parser.py), [spreadsheet_parser.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/ingestion/spreadsheet_parser.py), [ocr_engine.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/ingestion/ocr_engine.py)):
   - Streaming page-by-page PyMuPDF extraction; automatic per-page OCR when digital text density is low.
   - RapidOCR (PP-OCRv4 ONNX) with EXIF orientation & contrast normalization and optional Tesseract adapter.
   - Multi-sheet `.xlsx` (`openpyxl`), legacy `.xls` (`xlrd`), and `.csv` with cell/row provenance and warnings.
3. **Structured Extraction** ([extractor.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/extraction/extractor.py), [llm_providers.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/extraction/llm_providers.py)): Pluggable OpenAI / Gemini / Ollama strict JSON-schema extraction + zero-fabrication `heuristic_v1` baseline and `table_mapper_v1` for ledgers.
4. **Deterministic Financial Validation & Duplicate Detection** ([validator.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/validation/validator.py)): Pure Python `Decimal` rules (required fields, date sanity, negative/zero review flags, `subtotal + tax == total`, line-item arithmetic, line-item sum, OCR confidence, prompt-injection detection) + 3-layer duplicate detection.
5. **Reconciliation** ([reconciler.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/reconciliation/reconciler.py)): Deterministic matching and field-by-field comparison for both PDF↔Excel/CSV and PDF↔PDF without auto-modifying source records.
6. **Search Indexing** ([search_service.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/backend/app/services/search/search_service.py)): Keyword baseline filtering + chunked vector embeddings (`OpenAI` or `local_hash_v1`) with exact source citations.
