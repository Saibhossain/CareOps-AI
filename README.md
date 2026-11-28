# CareOps AI — Document Intelligence & Financial Reconciliation Platform

## 1. The Problem We Are Solving

High-volume back-office teams—such as **Care Guide BD** (`careguidebd.com`) supporting **Cottage Home Care Services** (`cottagehomecare.com`)—receive thousands of financial documents every day across mixed formats: digital PDFs, multi-page statements (up to ~1,000 pages), scanned receipts, mobile photos (`JPG`, `PNG`, `TIFF`), multi-sheet Excel workbooks (`XLSX`, `XLS`), and `CSV` ledgers.

Today, coordinators have to manually read each document, re-type invoice fields into internal systems, verify financial calculations (`subtotal + tax = total`, line-item sums), catch duplicate invoices, and perform **PDF-to-PDF** and **PDF-to-Excel** cross-verification by hand. This manual workflow is slow, difficult to audit, and prone to costly billing errors—while naive LLM wrappers introduce new risks like hallucinated numbers, floating-point drift, prompt injection, and silent batch failures.

## 2. How We Solve It

**CareOps AI** replaces manual data entry and brittle single-prompt scripts with a **deterministic-first, human-in-the-loop document intelligence pipeline**:

1. **Safe Multi-Format Ingestion & Streaming OCR:** Validates every uploaded file by magic-byte signature (blocking spoofed executables and VBA macros), streams multi-page PDFs page-by-page via PyMuPDF, automatically routes scanned/low-text pages and images to **RapidOCR (PP-OCRv4 ONNX)**, and parses every worksheet of `.xlsx`/`.xls`/`.csv` files with exact page/sheet/row/cell provenance. Corrupt files fail in isolation without stopping a batch.
2. **Evidence-Anchored AI Extraction:** Extracts `invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, and `line_items` into a strict Pydantic JSON schema (supporting **OpenAI**, **Google Gemini**, **Ollama**, and an offline zero-fabrication baseline). Missing or ambiguous fields stay `null` and are flagged for review—never invented.
3. **Pure Deterministic Financial Validation & Cross-Verification:** All monetary checks (`subtotal + tax == total`, line-item sums, rounding tolerance), 3-layer duplicate detection, and **PDF ↔ Excel/CSV** / **PDF ↔ PDF** reconciliation run in pure Python `Decimal` code—never delegated to an LLM.
4. **Searchable Human Review Workbench:** Indexes every document for **keyword filtering and semantic passage search**, and provides a Next.js split-screen UI where reviewers inspect original files alongside extracted values, submit audited corrections (triggering instant re-validation), and record approvals or rejections without erasing historical warnings.

## 3. System Architecture

```mermaid
flowchart LR
    UI["Next.js Web Workbench<br/>(Dashboard · Upload · Review · Reconciliation · Search · Jobs)"]
    API["FastAPI REST API<br/>(Auth · Magic-Byte Admission · OpenAPI)"]
    STORE["Private File Storage<br/>(UUID keys outside web root)"]
    QUEUE["Async Background Queue<br/>(Redis + Celery / Local Worker Pool)"]
    DB[("PostgreSQL + pgvector<br/>(SQLite WAL for local dev)")]

    subgraph PIPELINE["Idempotent Processing Pipeline"]
        P1["PDF / Image / Excel / CSV Parsers<br/>(PyMuPDF · RapidOCR · openpyxl · xlrd · csv)"]
        P2["Structured Extractor<br/>(OpenAI / Gemini / Ollama / heuristic_v1 + Prompt Guard)"]
        P3["Deterministic Financial Validator<br/>(Python Decimal + 3-Layer Duplicate Detection)"]
        P4["Search Indexer<br/>(Keyword Metadata + Chunked Embeddings)"]
    end

    RECON["Deterministic Reconciler<br/>(PDF ↔ Excel/CSV & PDF ↔ PDF)"]

    UI <-->|REST API| API
    API -->|Raw bytes| STORE
    API -->|Enqueue job_id| QUEUE
    API <--> DB
    API --> RECON
    RECON <--> DB
    QUEUE --> P1 --> P2 --> P3 --> P4
    P4 -->|Persist + Audit| DB
```

For deeper architectural trade-offs and the 15-table relational ER diagram, see [docs/architecture.md](docs/architecture.md) and [docs/database-schema.md](docs/database-schema.md).

---

## Core Engineering Principles

1. **Evidence before inference:** Absent or ambiguous fields remain `null` and are flagged for review (`due_date` is never substituted for `invoice_date`).
2. **Deterministic financial math:** All arithmetic (`subtotal + tax == total`, line-item sums, reconciliation deltas) uses exact Python `Decimal`, never an LLM or binary floating-point.
3. **Human in control:** AI extraction is a proposal; reviewers inspect original files side-by-side, submit audited corrections, and record approvals/rejections without erasing historical warnings.
4. **Failure isolation & security by default:** Magic-byte validation rejects spoofed binaries and VBA macro workbooks; corrupt files fail cleanly without halting a batch; untrusted document text is fenced against prompt injection.
5. **Measured claims only:** All metrics in [docs/evaluation.md](docs/evaluation.md) come from reproducible live execution against a labeled synthetic dataset (`eval/run_evaluation.py`).

---

## Repository Structure

```text
CareOps_AI/
├── README.md
├── .env.example
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                      # FastAPI app, CORS, security headers, safe error handler
│   │   ├── core/                        # Settings, SQLAlchemy DB, private storage, API auth
│   │   ├── models/entities.py           # 15 normalized ORM tables (Numeric/Decimal money)
│   │   ├── schemas/api.py               # Strict Pydantic v2 contracts
│   │   ├── api/routes.py                # 15+ REST endpoints + OpenAPI docs
│   │   ├── services/
│   │   │   ├── ingestion/               # Magic-byte classifier, PyMuPDF, RapidOCR/Tesseract, openpyxl, xlrd, CSV
│   │   │   ├── extraction/              # OpenAI / Gemini / Ollama JSON schema + heuristic_v1 baseline + prompt guard
│   │   │   ├── validation/              # Pure Decimal financial rules + 3-layer duplicate detection
│   │   │   ├── reconciliation/          # Deterministic PDF↔Excel/CSV & PDF↔PDF comparator
│   │   │   └── search/                  # Keyword filters + chunked semantic vector search
│   │   └── workers/                     # Idempotent pipeline, Celery+Redis worker, local worker pool
│   └── tests/                           # Pytest unit & full-stack integration suite (12/12 passing)
├── frontend/
│   ├── Dockerfile
│   ├── app/                             # Next.js 15 App Router pages (Dashboard, Upload, Documents, Review, Reconciliation, Search, Jobs)
│   ├── components/                      # Warm healthcare-operations navigation & status components
│   └── lib/api.ts                       # Typed REST client
├── eval/
│   ├── generate_dataset.py              # Synthetic healthcare-operations labeled corpus generator (zero PHI)
│   ├── run_evaluation.py                # Reproducible benchmark harness
│   └── results.json                     # Actual measured evaluation output
├── sample_data/                         # Generated synthetic PDFs, scans, images, XLSX, XLS, CSV, corrupt files
└── docs/
    ├── architecture.md                  # Mermaid architecture diagram & design trade-offs
    ├── database-schema.md               # ER diagram & entity descriptions
    ├── database-schema.sql              # Executable PostgreSQL 16 + pgvector DDL
    ├── pipeline.md                      # Stage state machine & failure handling
    ├── evaluation.md                    # Measured accuracy, latency, & 100-page stress benchmark
    ├── walkthrough-script.md            # 5-minute demo & recording script
    ├── ai-prompts-and-disclosure.md     # Exact prompts, injection guardrails, & AI assistance disclosure
    └── security-notes.md                # Implemented controls & production hardening notes
```

---

## Quickstart (Local Development — Zero External Services Required)

### Prerequisites
- Python `3.12+` (with `uv` or `pip`)
- Node.js `20+` and `npm`

### 1. Start the Backend API (`http://localhost:8000`)

```bash
cp .env.example .env
cd backend
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Interactive OpenAPI docs are available at `http://localhost:8000/docs`.

### 2. Start the Next.js Frontend (`http://localhost:3000`)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` to use the CareOps AI web workbench. Upload files from `sample_data/` to immediately exercise digital PDFs, OCR scans, images, Excel/CSV ledgers, reconciliation, and search.

### 3. Enable Live LLM Extraction (Optional)

By default (`EXTRACTION_PROVIDER=auto` with no API keys set), CareOps AI uses `heuristic_v1` (strict evidence-anchored extraction) for unstructured documents and `table_mapper_v1` for Excel/CSV, plus `local_hash_v1` embeddings for semantic search. To enable live LLM extraction and neural embeddings, configure `.env`:

```bash
# OpenAI structured outputs + text-embedding-3-small
EXTRACTION_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini

# OR Google Gemini structured JSON
EXTRACTION_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash

# OR Local Ollama
EXTRACTION_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:8b
```

---

## Production / Full-Stack Packaging (Docker Compose)

Runs **PostgreSQL 16 + pgvector**, **Redis 7**, **FastAPI backend**, **Celery background worker**, and **Next.js frontend**:

```bash
cp .env.example .env
docker compose up --build
```

---

## REST API Surface (`/api/v1`)

| Method & Path | Purpose |
| :--- | :--- |
| `POST /api/v1/documents` | Multi-file upload with magic-byte validation, SHA-256 checksum, private storage, and async job creation |
| `GET /api/v1/documents` | Paginated document list with status, review status, format, and filename filters |
| `GET /api/v1/documents/{document_id}` | Metadata, parsed pages/sheets, latest job, and audit events |
| `GET /api/v1/documents/{document_id}/file` | Authenticated safe file preview/download (`X-Content-Type-Options: nosniff`) |
| `GET /api/v1/documents/{document_id}/result` | Extracted invoices, line items, per-field evidence, validation findings, duplicate alerts, corrections |
| `GET /api/v1/jobs` & `GET /api/v1/jobs/{job_id}` | Background job stage progress, per-stage timings (ms), attempts, and safe error details |
| `POST /api/v1/documents/{document_id}/reprocess` | Idempotent reprocessing creating a fresh attempt while preserving audit history |
| `POST /api/v1/invoices/{invoice_id}/corrections` | Submit audited manual field corrections and automatically re-run deterministic validation |
| `POST /api/v1/invoices/{invoice_id}/approve` | Record human approval or rejection while preserving historical validation warnings |
| `POST /api/v1/reconciliation-runs` | Run deterministic PDF↔Excel/CSV or PDF↔PDF cross-verification |
| `GET /api/v1/reconciliation-runs` & `/{run_id}` | Retrieve reconciliation summary, matches, field-by-field deltas, and exact provenance |
| `GET /api/v1/search` | Keyword, semantic, or hybrid search with supplier, invoice #, date, amount, currency, and review filters |
| `GET /api/v1/dashboard/summary` | Operational queue counts, failure list, format breakdown, and median latency |
| `GET /api/v1/health` | Service, DB, OCR, queue, and extraction provider health check |

---

## Running Tests & Reproducible Evaluation

```bash
# 1. Backend unit & end-to-end API tests (12/12 passing)
cd backend && .venv/bin/pytest -v

# 2. Backend static linting
.venv/bin/ruff check app tests

# 3. Reproducible evaluation benchmark (generates sample_data/ and eval/results.json)
cd .. && backend/.venv/bin/python eval/run_evaluation.py

# 4. Frontend TypeScript check, ESLint, and production build
cd frontend && npm run typecheck && npm run lint && npm run build
```

---

## Deliverables Checklist

1. **Git repository with source code** — Clean repository with `.gitignore` and zero committed secrets.
2. **README & setup instructions** — This document + `.env.example` + `docker-compose.yml`.
3. **Architecture diagram & database schema** — [docs/architecture.md](docs/architecture.md), [docs/database-schema.md](docs/database-schema.md), [docs/database-schema.sql](docs/database-schema.sql).
4. **Working backend API & frontend** — Verified FastAPI REST API + Next.js 15 App Router UI.
5. **PDF, image, Excel, and CSV pipelines** — PyMuPDF streaming, RapidOCR/Tesseract, `openpyxl`, `xlrd`, encoding/delimiter-aware CSV.
6. **Automated tests & results** — `backend/tests/` (12/12 passing) + [docs/test-results.md](docs/test-results.md).
7. **Evaluation report with actual measured metrics** — [docs/evaluation.md](docs/evaluation.md) + [eval/results.json](eval/results.json).
8. **Walkthrough plan/script** — [docs/walkthrough-script.md](docs/walkthrough-script.md).
9. **AI prompts & disclosure** — [docs/ai-prompts-and-disclosure.md](docs/ai-prompts-and-disclosure.md).

## Known Limitations

- **Unstructured Real-World Vendor Templates:** The offline `heuristic_v1` baseline handles explicitly labeled invoice layouts reliably, but messy, free-form, or heavily stylized real vendor PDFs require enabling a live LLM provider (`OPENAI_API_KEY`, `GEMINI_API_KEY`, or `OLLAMA_MODEL`).
- **Docker Verification:** `docker-compose.yml` and Dockerfiles are provided and structured for PostgreSQL 16 + pgvector + Redis + Celery, though Docker daemon access was restricted in this sandboxed build environment, so end-to-end verification ran against the local SQLite WAL + local background worker mode.
- **Enterprise Auth & Malware Scanning:** Single-token API authentication (`API_AUTH_TOKEN`) is built in; multi-tenant RBAC/OIDC and antivirus scanning (ClamAV) are documented in [docs/security-notes.md](docs/security-notes.md) as production deployment next steps.
