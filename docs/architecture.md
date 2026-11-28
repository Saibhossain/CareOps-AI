# CareOps AI — System Architecture

## 1. Mission Alignment

CareOps AI is designed for high-volume healthcare back-office and BPO operations (such as **Care Guide BD** supporting **Cottage Home Care Services**). Back-office coordinators reconcile vendor invoices, medical supply statements, caregiver billing sheets, scanned receipts, and Excel/CSV ledgers daily. CareOps AI automates ingestion, OCR, extraction, deterministic financial verification, and cross-document reconciliation while keeping human reviewers in control of final approval.

## 2. High-Level Architecture Diagram

```mermaid
flowchart LR
    UI["Next.js Web Workbench<br/>(Dashboard, Upload, Review, Reconciliation, Search, Jobs)"]
    API["FastAPI REST API<br/>(Auth, Admission Control, OpenAPI)"]
    STORE["Private File Storage<br/>(UUID keys, outside web root; S3 adapter-ready)"]
    QUEUE["Async Worker Queue<br/>(Redis + Celery in Docker / Local Pool in Dev)"]
    DB[("PostgreSQL + pgvector<br/>(SQLite fallback for local dev)")]

    subgraph PIPELINE["Document Processing Pipeline (Idempotent)"]
        P1["Format Classifier<br/>(Magic Bytes + Limits)"]
        P2["Streaming PDF Parser<br/>(PyMuPDF page-by-page)"]
        P3["OCR Engine<br/>(RapidOCR PP-OCRv4 ONNX / Tesseract)"]
        P4["Spreadsheet & CSV Parser<br/>(openpyxl, xlrd, csv — no macros)"]
        P5["Structured Extractor<br/>(OpenAI / Gemini / Ollama JSON Schema + heuristic_v1)"]
        P6["Deterministic Validator<br/>(Python Decimal + Duplicate Layers)"]
        P7["Search Indexer<br/>(Keyword + Chunked Embeddings)"]
    end

    RECON["Deterministic Reconciler<br/>(PDF ↔ Excel/CSV & PDF ↔ PDF)"]

    UI <-->|HTTPS JSON / Multipart| API
    API -->|Save raw bytes| STORE
    API -->|Enqueue job_id| QUEUE
    API <--> DB
    API --> RECON
    RECON <--> DB
    QUEUE --> P1
    P1 --> P2 & P3 & P4
    P2 -->|Low-text pages| P3
    P2 & P3 & P4 --> P5
    P5 --> P6 --> P7
    P7 -->|Persist + Audit| DB
```

## 3. Core Architectural Decisions & Trade-offs

| Decision | Choice | Rationale & Trade-off |
| :--- | :--- | :--- |
| **Financial Arithmetic** | Pure Python `Decimal` rules (`validator.py`) | LLMs are probabilistic and must never compute totals or decide financial validity. `Decimal` eliminates IEEE-754 float drift. |
| **OCR Engine** | `rapidocr-onnxruntime` (PaddleOCR PP-OCRv4 ONNX) + optional Tesseract adapter | Zero OS-level binary dependencies for local runs while providing line-level confidence scores. Easily swapped to Tesseract via `OCR_ENGINE=tesseract`. |
| **Large PDF Scalability (~1000 pages)** | Streaming page-by-page PyMuPDF (`doc.load_page(idx)`) | Keeps memory bounded by never rasterizing an entire 1,000-page PDF at once; routes only low-text pages (`< 40` non-whitespace chars) to OCR. |
| **AI Extraction** | Pluggable `OpenAI` / `Gemini` / `Ollama` strict JSON schema + `heuristic_v1` baseline | Supports production LLMs via `.env` without hardcoding a single vendor, and stays testable offline without fabricating values or requiring paid keys in CI. |
| **Background Queue** | Redis + Celery (`QUEUE_BACKEND=celery`) + local `ThreadPoolExecutor` (`QUEUE_BACKEND=local`) | Production Docker Compose runs real Redis + Celery workers with retries/backoff; local mode allows zero-infrastructure quickstart while keeping uploads non-blocking. |
| **Database & Vector Search** | SQLAlchemy 2.0 ORM supporting PostgreSQL + `pgvector` and local SQLite | Same relational model and provenance tables run identically in Docker (Postgres 16 + pgvector) and local quickstart/CI (SQLite WAL). |
| **Security by Default** | Magic-byte inspection, macro rejection, path-traversal guard, prompt-injection fencing, optional Bearer/API-Key auth | Treats every uploaded file and OCR string as untrusted input. |
