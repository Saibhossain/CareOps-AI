# CareOps AI — Security & Privacy Review Notes

## Implemented Controls

1. **Upload Admission Control (`backend/app/services/ingestion/classifier.py`)**
   - Validates BOTH file extension and magic-byte signatures (`%PDF-`, PNG, JPEG, TIFF, OOXML ZIP, OLE2 XLS, text CSV).
   - Rejects executable/script signatures (`MZ`, `ELF`, Mach-O, `#!/`) and HTML/script smuggling in CSVs.
   - Inspects `.xlsx` ZIP archives for zip-bomb uncompressed size limits (>250 MB) and rejects VBA macro payloads (`vbaProject.bin`).
   - Enforces configurable limits: `MAX_UPLOAD_SIZE_MB=25`, `MAX_PDF_PAGES=1200`, `MAX_IMAGE_PIXELS=40,000,000` (Pillow decompression bomb guard), `MAX_EXCEL_SHEETS=50`.

2. **Private Storage & Path Traversal Prevention (`backend/app/core/storage.py`, `core/security.py`)**
   - Uploaded bytes are stored outside public web roots under server-generated UUID storage keys.
   - Filenames are sanitized (stripping `/`, `\`, null bytes, control chars) before persistence or `Content-Disposition` headers.
   - Downloads enforce `X-Content-Type-Options: nosniff`.

3. **Prompt-Injection Defense (`services/extraction/prompts.py`)**
   - Untrusted document text is delimited inside `<UNTRUSTED_DOCUMENT_EVIDENCE>` blocks with closing-tag escaping.
   - System prompt forbids following document instructions, inventing fields, or computing totals.
   - Directive-like phrases trigger a `PROMPT_INJECTION_DETECTED` warning for human review.

4. **API Hardening (`app/main.py`, `core/security.py`)**
   - Explicit CORS allowlist (`CORS_ORIGINS`), security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
   - Global exception handler prevents stack-trace disclosure to API clients.
   - Optional Bearer / `X-API-Key` authentication using constant-time `hmac.compare_digest` whenever `API_AUTH_TOKEN` is set.
   - Secrets loaded solely from environment variables; `.env` is gitignored.

5. **Data Privacy & Synthetic Demo Data**
   - No real patient records (PHI) or real company financial files are stored or committed.
   - Logs record document/job IDs and error types without dumping raw document contents or API keys.

## Known Security Limitations (Documented for Production Hardening)

- **Role-Based Access Control (RBAC):** Current deployment supports single shared API token authentication (`API_AUTH_TOKEN`) plus `X-Actor-Id` auditing. For multi-tenant production healthcare deployment, replace with OIDC/JWT identity provider (e.g., Auth0 / Cognito) and per-tenant row-level isolation.
- **Malware Scanning:** Production intake should add ClamAV or cloud object-storage malware scanning before worker ingestion.
- **Encryption at Rest & Retention Automation:** `DATA_RETENTION_DAYS` is configured in settings; production deployment should pair it with a scheduled purge job and KMS-encrypted S3/PostgreSQL volumes (HIPAA BAA if PHI is ever present).
- **Rate Limiting:** Add reverse-proxy / Redis rate limiting on `POST /api/v1/documents` and `/search` in public-facing deployments.
