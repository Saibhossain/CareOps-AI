/**
 * Typed REST client for CareOps AI Backend API.
 */

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000/api/v1";

function buildHeaders(extra?: HeadersInit): HeadersInit {
  const headers: Record<string, string> = {
    "X-Actor-Id": "careops-reviewer",
  };
  const token = process.env.NEXT_PUBLIC_API_TOKEN;
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (extra && !(extra instanceof Headers) && !Array.isArray(extra)) {
    Object.assign(headers, extra);
  }
  return headers;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: buildHeaders(init?.headers),
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      msg = body?.detail?.message || body?.message || msg;
    } catch {
      // ignore json parse failure
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export interface HealthResponse {
  status: string;
  app: string;
  environment: string;
  database: string;
  queue_backend: string;
  ocr: { configured: string; rapidocr: string; tesseract: string };
  extraction_provider: string;
  auth_enforced: boolean;
}

export interface DashboardSummary {
  total_documents: number;
  total_invoices: number;
  needs_review_count: number;
  approved_invoices: number;
  failed_documents: number;
  validation_error_count: number;
  duplicate_candidates: number;
  reconciliation_runs: number;
  median_processing_ms: number | null;
  status_breakdown: Record<string, number>;
  category_breakdown: Record<string, number>;
  review_queue: Array<{
    document_id: string;
    original_filename: string;
    file_category: string;
    status: string;
    review_status: string;
    created_at: string;
  }>;
  recent_failures: Array<{
    document_id: string;
    original_filename: string;
    error_code: string | null;
    error_message: string | null;
    created_at: string;
  }>;
}

export interface DocumentSummary {
  id: string;
  original_filename: string;
  file_extension: string;
  detected_mime: string;
  file_category: string;
  file_size_bytes: number;
  sha256_checksum: string;
  uploader: string;
  status: string;
  review_status: string;
  page_count: number | null;
  sheet_count: number | null;
  error_code: string | null;
  error_message: string | null;
  latest_job_id: string | null;
  invoice_count: number;
  finding_error_count: number;
  created_at: string;
  updated_at: string;
}

export interface ValidationFinding {
  id: string;
  rule_id: string;
  severity: "error" | "warning" | "info";
  status: string;
  field: string | null;
  expected: string | null;
  observed: string | null;
  difference: string | null;
  message: string;
  source_references_json: Array<Record<string, unknown>>;
}

export interface LineItem {
  id: string;
  line_index: number;
  description: string | null;
  quantity: string | null;
  unit_price: string | null;
  amount: string | null;
  source_location_json: Record<string, unknown>;
}

export interface CorrectionRecord {
  id: string;
  field_name: string;
  original_value: string | null;
  corrected_value: string | null;
  reason: string | null;
  actor: string;
  created_at: string;
}

export interface InvoiceRecord {
  id: string;
  document_id: string;
  record_index: number;
  source_location_json: Record<string, unknown>;
  invoice_number: string | null;
  invoice_date: string | null;
  raw_invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: string | null;
  tax: string | null;
  total: string | null;
  currency: string | null;
  raw_amounts_json: Record<string, string | null>;
  field_evidence_json: Record<string, Record<string, unknown>>;
  requires_manual_review: boolean;
  review_reasons_json: string[];
  review_status: string;
  approved_by: string | null;
  approved_at: string | null;
  review_note: string | null;
  extraction_provider: string;
  extraction_model: string;
  prompt_version: string;
  schema_version: string;
  duplicate_status: string;
  duplicate_evidence_json: Array<Record<string, unknown>>;
  line_items: LineItem[];
  findings: ValidationFinding[];
  corrections: CorrectionRecord[];
}

export interface JobRecord {
  id: string;
  document_id: string;
  original_filename?: string;
  status: string;
  current_stage: string;
  attempt_count: number;
  max_attempts: number;
  stage_timings_ms: Record<string, number>;
  total_duration_ms: number | null;
  error_stage: string | null;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  attempts: Array<{
    id: string;
    attempt_number: number;
    status: string;
    stage_reached: string;
    duration_ms: number | null;
    error_code: string | null;
    error_message: string | null;
    parser_version: string | null;
    ocr_engine: string | null;
    model_version: string | null;
    prompt_version: string | null;
    started_at: string;
    finished_at: string | null;
  }>;
}

export interface DocumentDetailResponse {
  document: DocumentSummary & { metadata: Record<string, unknown> };
  pages: Array<{
    page_number: number;
    extraction_method: string;
    char_count: number;
    ocr_confidence: number | null;
    ocr_engine: string | null;
    low_confidence_flag: boolean;
    warnings_json: string[];
    text_preview: string;
  }>;
  sheets: Array<{
    sheet_name: string;
    sheet_index: number;
    row_count: number;
    column_count: number;
    header_row_index: number | null;
    headers_json: string[];
    sample_rows_json: Array<Record<string, string | null>>;
    warnings_json: string[];
  }>;
  latest_job: JobRecord | null;
  audit_events: Array<{
    id: string;
    entity_type: string;
    entity_id: string;
    event_type: string;
    actor: string;
    payload_json: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface DocumentResultResponse {
  document_id: string;
  original_filename: string;
  file_category: string;
  status: string;
  review_status: string;
  error_code: string | null;
  error_message: string | null;
  invoices: InvoiceRecord[];
  page_count: number | null;
  sheet_count: number | null;
}

export interface UploadResponse {
  accepted: Array<{
    document_id: string;
    job_id: string;
    filename: string;
    file_category: string;
    status: string;
    duplicate_file_of: string | null;
  }>;
  rejected: Array<{
    filename: string;
    error_code: string;
    message: string;
  }>;
}

export interface ReconciliationRun {
  id: string;
  mode: string;
  left_document_ids: string[];
  right_document_ids: string[];
  status: string;
  tolerance: string;
  summary: Record<string, number>;
  created_by: string;
  created_at: string;
  matches: Array<{
    id: string;
    left_document_id: string | null;
    left_invoice_id: string | null;
    left_location_json: Record<string, unknown>;
    right_document_id: string | null;
    right_invoice_id: string | null;
    right_location_json: Record<string, unknown>;
    match_status: string;
    match_score: number;
    match_basis: string;
    requires_review: boolean;
    field_results: Array<{
      field_name: string;
      left_value: string | null;
      right_value: string | null;
      status: string;
      difference: string | null;
    }>;
  }>;
}

export interface SearchResponse {
  mode: string;
  query: string | null;
  total: number;
  page: number;
  page_size: number;
  semantic_note: string | null;
  items: Array<{
    document_id: string;
    original_filename: string;
    file_category: string;
    document_status: string;
    review_status: string;
    invoice_id: string | null;
    invoice_number: string | null;
    invoice_date: string | null;
    supplier_name: string | null;
    customer_name: string | null;
    total: string | null;
    currency: string | null;
    match_mode: string;
    score: number;
    snippet: string;
    source_location: Record<string, unknown>;
  }>;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/health"),
  dashboard: () => apiFetch<DashboardSummary>("/dashboard/summary"),
  listDocuments: (params?: Record<string, string>) => {
    const qs = params ? `?${new URLSearchParams(params).toString()}` : "";
    return apiFetch<{ total: number; page: number; page_size: number; items: DocumentSummary[] }>(
      `/documents${qs}`,
    );
  },
  getDocument: (id: string) => apiFetch<DocumentDetailResponse>(`/documents/${id}`),
  getDocumentResult: (id: string) => apiFetch<DocumentResultResponse>(`/documents/${id}/result`),
  documentFileUrl: (id: string) => `${API_BASE}/documents/${id}/file`,
  uploadDocuments: async (files: File[]): Promise<UploadResponse> => {
    const form = new FormData();
    for (const f of files) {
      form.append("files", f);
    }
    const res = await fetch(`${API_BASE}/documents`, {
      method: "POST",
      body: form,
      headers: buildHeaders(),
    });
    if (!res.ok) {
      throw new Error(`Upload failed (${res.status})`);
    }
    return res.json() as Promise<UploadResponse>;
  },
  reprocessDocument: (id: string) =>
    apiFetch<{ document_id: string; job_id: string; status: string }>(`/documents/${id}/reprocess`, {
      method: "POST",
    }),
  listJobs: (statusFilter?: string) => {
    const qs = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
    return apiFetch<{ total: number; items: JobRecord[] }>(`/jobs${qs}`);
  },
  getJob: (id: string) => apiFetch<JobRecord>(`/jobs/${id}`),
  submitCorrections: (
    invoiceId: string,
    corrections: Array<{ field_name: string; corrected_value: string | null; reason?: string }>,
    actor?: string,
  ) =>
    apiFetch<InvoiceRecord>(`/invoices/${invoiceId}/corrections`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ corrections, actor }),
    }),
  approveInvoice: (invoiceId: string, decision: "approved" | "rejected", note: string, actor?: string) =>
    apiFetch<InvoiceRecord>(`/invoices/${invoiceId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, note, actor }),
    }),
  listReconciliationRuns: () => apiFetch<ReconciliationRun[]>("/reconciliation-runs"),
  createReconciliationRun: (payload: {
    mode: "pdf_vs_spreadsheet" | "document_vs_document";
    left_document_ids: string[];
    right_document_ids: string[];
    tolerance?: string;
  }) =>
    apiFetch<ReconciliationRun>("/reconciliation-runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  search: (params: Record<string, string>) => {
    const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== ""));
    const qs = new URLSearchParams(clean).toString();
    return apiFetch<SearchResponse>(`/search?${qs}`);
  },
};
