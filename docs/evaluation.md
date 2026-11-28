# CareOps AI — Evaluation Report (Measured Results)

> [!IMPORTANT]
> All metrics below are **actual measured outputs** produced by executing [run_evaluation.py](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/eval/run_evaluation.py) against the live FastAPI pipeline and persisted to [results.json](file:///Users/mdsaibhossain/code/praxic-company-project/CareOps_AI/eval/results.json). Because the test corpus (`careops_synth_v1`) consists of synthetic healthcare-operations invoices and spreadsheets, these results verify end-to-end engineering correctness and OCR/parsing accuracy under controlled conditions—they must **not** be treated as proof of real-world production financial accuracy on unseen messy vendor templates without evaluating on a held-out real document sample.

## 1. Test Conditions & Provenance

| Parameter | Value |
| :--- | :--- |
| **Evaluation Timestamp (UTC)** | `2026-11-28T17:17:19Z` |
| **Dataset Version** | `careops_synth_v1` (100% synthetic vendor invoices; zero PHI) |
| **Hardware & Runtime** | Apple Silicon (`Darwin arm64`), Python `3.12.4`, SQLite WAL |
| **OCR Engine** | `rapidocr-onnxruntime 1.4.4` (PaddleOCR PP-OCRv4 ONNX) at 200 DPI |
| **Extraction Mode** | `heuristic_v1` (deterministic evidence-anchored baseline; no external LLM key set) + `table_mapper_v1` for Excel/CSV |
| **Rounding Tolerance** | `Decimal("0.01")` |
| **Automated Test Suite** | `pytest` — **12 / 12 passed** in `7.22 s` |

## 2. Corpus Composition (N = 16 Files, 17 Evaluated Invoice Records + 100-Page Stress PDF)

- **Valid files (14):** 5 digital PDFs (clean, arithmetic mismatch, missing fields w/ due-date decoy, prompt-injection payload, duplicate invoice), 1 multi-page digital PDF (5 pages), 1 clean scanned PDF (image-only), 1 low-contrast scanned PDF, 1 PNG, 1 JPG, 1 multi-frame TIFF (2 frames), 1 multi-sheet `.xlsx` (3 sheets, merged cells, formula cell, 4 invoice rows), 1 legacy `.xls` (1 row), 1 semicolon-delimited `.csv` with 1 valid row + 1 malformed extra-column row.
- **Invalid / adversarial files (2):** 1 truncated corrupt PDF (`%PDF-1.7` header with broken body) and 1 Windows PE executable (`MZ...`) spoofed with a `.pdf` extension.
- **Scale stress file (1):** 100-page digital PDF invoice streamed page-by-page.

## 3. Headline Measured Metrics

| Metric | Denominator | Measured Result |
| :--- | :--- | :--- |
| **Valid Document Processing Success Rate** | 14 valid multi-format files | **100.0% (14 / 14)** |
| **Valid Document Failure Rate** | 14 valid multi-format files | **0.0% (0 / 14)** |
| **Corrupt / Spoofed File Safe Isolation Rate** | 2 invalid/adversarial files | **100.0% (2 / 2)** |
| **Field-Level Exact Accuracy** | 136 fields (17 invoices × 8 fields) | **100.0% (136 / 136)** |
| **Numeric Exact Accuracy (`subtotal`, `tax`, `total`)** | 51 numeric fields | **100.0% (51 / 51)** |
| **Numeric Accuracy (±0.01 Tolerance)** | 51 numeric fields | **100.0% (51 / 51)** |
| **Invoice-Level Complete-Record Accuracy** | 17 evaluated invoice records | **100.0% (17 / 17)** |
| **Duplicate Detection Precision / Recall** | 1 positive duplicate + 10 non-duplicates | **1.00 Precision / 1.00 Recall** (`TP=1, FP=0, FN=0`) |
| **PDF-vs-Excel Reconciliation Ground-Truth Match** | 3 PDFs vs 4-row XLSX ledger | **100% Exact** (`matched=2`, `mismatched=1`, `missing_in_left=1`) |
| **Median Processing Latency (valid docs)** | 14 valid files | **66.81 ms** |
| **P95 Processing Latency (valid docs)** | 14 valid files | **1,853.44 ms** |
| **100-Page Digital PDF Streaming Throughput** | 100 pages | **268.77 ms (372.1 pages/sec)** |

## 4. Per-Field Accuracy Breakdown

| Field | Exact Matches | Within ±0.01 Tolerance | Total Evaluated | Accuracy |
| :--- | :---: | :---: | :---: | :---: |
| `invoice_number` | 17 | 17 | 17 | 100.0% |
| `invoice_date` | 17 | 17 | 17 | 100.0% |
| `supplier_name` | 17 | 17 | 17 | 100.0% |
| `customer_name` | 17 | 17 | 17 | 100.0% |
| `subtotal` | 17 | 17 | 17 | 100.0% |
| `tax` | 17 | 17 | 17 | 100.0% |
| `total` | 17 | 17 | 17 | 100.0% |
| `currency` | 17 | 17 | 17 | 100.0% |

*Note:* On `03_missing_fields_digital.pdf`, `invoice_date` and `tax` were intentionally omitted while `Due Date: 2026-04-01` was printed; CareOps AI correctly returned `null` for both fields and flagged `REQUIRED_FIELD_MISSING` rather than fabricating values.

## 5. Per-Format Performance & Latency

| Format | Files | Succeeded | Median Latency (ms) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `digital_pdf` | 5 | 5 | 15.04 | Includes arithmetic error, missing fields, prompt injection, duplicate |
| `multipage_pdf` (5 pg) | 1 | 1 | 17.00 | Extracts header on page 1 and payable totals on page 5 |
| `scanned_pdf` | 1 | 1 | 1,853.44 | Image-only PDF routed automatically to RapidOCR |
| `scanned_pdf_low_quality` | 1 | 1 | 1,454.39 | Contrast normalization + RapidOCR |
| `png` | 1 | 1 | 1,198.65 | Direct RapidOCR |
| `jpg` | 1 | 1 | 1,075.39 | Direct RapidOCR |
| `tiff` (2-frame) | 1 | 1 | 2,435.64 | Multi-frame TIFF OCR across both frames |
| `xlsx` (3 sheets) | 1 | 1 | 69.03 | Merged-cell & formula warnings preserved; 4 ledger rows extracted |
| `xls` (legacy BIFF) | 1 | 1 | 64.60 | Parsed via `xlrd` |
| `csv` (semicolon) | 1 | 1 | 39.10 | Delimiter auto-detected; extra-column malformed row preserved with warning |
| `corrupt_pdf` | 1 | 0 (isolated) | 11.20 | Marked `failed` (`CORRUPT_PDF`) without affecting batch |
| `spoofed_binary` | 1 | 0 (rejected) | 3.27 | Blocked at upload admission (`DISALLOWED_BINARY_SIGNATURE`) |

## 6. Reproducing This Evaluation

```bash
# Run automated backend unit + integration tests
cd backend && .venv/bin/pytest -v

# Regenerate synthetic dataset and re-run benchmark
cd .. && backend/.venv/bin/python eval/run_evaluation.py
```

To benchmark with a live LLM provider (recommended when evaluating arbitrary unstandardized real-world invoices):

```bash
EXTRACTION_PROVIDER=openai OPENAI_API_KEY=sk-... backend/.venv/bin/python eval/run_evaluation.py
# or
EXTRACTION_PROVIDER=gemini GEMINI_API_KEY=... backend/.venv/bin/python eval/run_evaluation.py
```
