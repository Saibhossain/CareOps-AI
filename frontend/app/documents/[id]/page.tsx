"use client";

import { use, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  RefreshCw,
  Save,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import {
  api,
  DocumentDetailResponse,
  DocumentResultResponse,
  InvoiceRecord,
} from "@/lib/api";
import { formatBytes, formatLocation, StatusBadge } from "@/components/StatusBadge";

type TabId = "review" | "evidence" | "audit";

const EDITABLE_FIELDS = [
  { key: "invoice_number", label: "Invoice Number", type: "text", hint: "Exact printed identifier" },
  { key: "invoice_date", label: "Invoice Date", type: "text", hint: "YYYY-MM-DD (invoice issue date, not due date)" },
  { key: "supplier_name", label: "Supplier Name", type: "text", hint: "Vendor / issuer" },
  { key: "customer_name", label: "Customer Name", type: "text", hint: "Billed-to party" },
  { key: "currency", label: "Currency", type: "text", hint: "ISO code (USD, EUR, GBP, BDT, CAD)" },
  { key: "subtotal", label: "Subtotal", type: "text", hint: "Exact decimal (e.g. 1000.00)" },
  { key: "tax", label: "Tax", type: "text", hint: "Tax amount (e.g. 80.00)" },
  { key: "total", label: "Total", type: "text", hint: "Final payable total (e.g. 1080.00)" },
] as const;

export default function DocumentDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [detail, setDetail] = useState<DocumentDetailResponse | null>(null);
  const [result, setResult] = useState<DocumentResultResponse | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("review");
  const [selectedInvoiceIdx, setSelectedInvoiceIdx] = useState(0);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [correctionReason, setCorrectionReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Native <dialog> ref for Approve/Reject confirmation (modern-web-guidance: dialog)
  const decisionDialogRef = useRef<HTMLDialogElement>(null);
  const [pendingDecision, setPendingDecision] = useState<"approved" | "rejected">("approved");
  const [decisionNote, setDecisionNote] = useState("");

  async function loadAll() {
    setErrorMsg(null);
    try {
      const [det, res] = await Promise.all([api.getDocument(id), api.getDocumentResult(id)]);
      setDetail(det);
      setResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load document.");
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const currentInvoice: InvoiceRecord | undefined = result?.invoices[selectedInvoiceIdx];

  useEffect(() => {
    if (!currentInvoice) return;
    setFormValues({
      invoice_number: currentInvoice.invoice_number ?? "",
      invoice_date: currentInvoice.invoice_date ?? currentInvoice.raw_invoice_date ?? "",
      supplier_name: currentInvoice.supplier_name ?? "",
      customer_name: currentInvoice.customer_name ?? "",
      currency: currentInvoice.currency ?? "",
      subtotal: currentInvoice.subtotal ?? "",
      tax: currentInvoice.tax ?? "",
      total: currentInvoice.total ?? "",
    });
  }, [currentInvoice]);

  async function handleSaveCorrections(e: React.FormEvent) {
    e.preventDefault();
    if (!currentInvoice) return;
    setSaving(true);
    setFeedback(null);
    setErrorMsg(null);

    const changed: Array<{ field_name: string; corrected_value: string | null; reason?: string }> = [];
    for (const f of EDITABLE_FIELDS) {
      const orig = String((currentInvoice as unknown as Record<string, unknown>)[f.key] ?? "");
      const next = (formValues[f.key] ?? "").trim();
      if (next !== orig) {
        changed.push({
          field_name: f.key,
          corrected_value: next === "" ? null : next,
          reason: correctionReason.trim() || "Manual reviewer adjustment",
        });
      }
    }

    if (changed.length === 0) {
      setFeedback("No field values were changed.");
      setSaving(false);
      return;
    }

    try {
      await api.submitCorrections(currentInvoice.id, changed);
      setCorrectionReason("");
      setFeedback(`Saved ${changed.length} correction(s) and re-ran deterministic validation.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save corrections.");
    } finally {
      setSaving(false);
    }
  }

  function openDecisionModal(decision: "approved" | "rejected") {
    setPendingDecision(decision);
    setDecisionNote("");
    decisionDialogRef.current?.showModal();
  }

  async function confirmDecision() {
    if (!currentInvoice) return;
    setSaving(true);
    setFeedback(null);
    setErrorMsg(null);
    try {
      await api.approveInvoice(
        currentInvoice.id,
        pendingDecision,
        decisionNote.trim() || `Marked ${pendingDecision} by reviewer`,
      );
      decisionDialogRef.current?.close();
      setFeedback(`Invoice ${pendingDecision}. Historical findings and audit history preserved.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to record decision.");
    } finally {
      setSaving(false);
    }
  }

  async function handleReprocess() {
    setSaving(true);
    setFeedback(null);
    try {
      const res = await api.reprocessDocument(id);
      setFeedback(`Queued reprocessing job ${res.job_id.slice(0, 8)}... Refreshing status.`);
      setTimeout(loadAll, 1200);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Reprocess request failed.");
    } finally {
      setSaving(false);
    }
  }

  if (!detail || !result) {
    return (
      <div className="py-12 text-center text-sm text-[#4e5d61]">
        {errorMsg ? <span className="text-[#991b1b]">{errorMsg}</span> : "Loading document workbench..."}
      </div>
    );
  }

  const doc = detail.document;
  const isPdf = doc.file_category === "pdf";
  const isPreviewableImage = ["jpg", "png"].includes(doc.file_extension);

  return (
    <div className="space-y-5">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <Link href="/documents" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0f5c5c] hover:underline">
            <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
            Back to Documents
          </Link>
          <div className="flex flex-wrap items-center gap-2.5 mt-1">
            <h1 className="text-xl sm:text-2xl font-bold text-[#1c282b] break-all">
              {doc.original_filename}
            </h1>
            <StatusBadge status={doc.status} />
            <StatusBadge status={doc.review_status} />
          </div>
          <p className="text-xs text-[#4e5d61] mt-1">
            {doc.file_extension.toUpperCase()} · {formatBytes(doc.file_size_bytes)} · SHA-256{" "}
            <code className="font-mono">{doc.sha256_checksum.slice(0, 14)}</code>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={api.documentFileUrl(doc.id)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#d6cdc0] bg-white text-xs font-semibold text-[#1c282b] hover:bg-[#f3efe8]"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Source File
          </a>
          <button
            type="button"
            disabled={saving}
            onClick={handleReprocess}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#0f5c5c] text-[#0f5c5c] bg-white text-xs font-semibold hover:bg-[#e6f2f1] cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Reprocess
          </button>
        </div>
      </div>

      {/* Polite live region for action announcements (modern-web-guidance: accessible-error-announcement) */}
      <div aria-live="polite" className="space-y-2">
        {feedback && (
          <div className="rounded-xl border border-[#b7e1ce] bg-[#e6f4ee] px-4 py-2.5 text-sm text-[#145a3e] font-medium">
            {feedback}
          </div>
        )}
        {errorMsg && (
          <div role="alert" className="rounded-xl border border-[#fca5a5] bg-[#fee2e2] px-4 py-2.5 text-sm text-[#991b1b] font-medium">
            {errorMsg}
          </div>
        )}
      </div>

      {doc.error_message && (
        <div role="alert" className="rounded-xl border border-[#fca5a5] bg-[#fef2f2] p-4 text-sm text-[#991b1b]">
          <strong>Processing Error ({doc.error_code}):</strong> {doc.error_message}
        </div>
      )}

      {/* Split Workspace: Source Preview (Left) + Extracted Review Workbench (Right) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left: Source Preview */}
        <section className="xl:col-span-5 rounded-2xl border border-[#e6dfd3] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#efeae0] bg-[#faf8f4] flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#1c282b]">Source Document Preview</h2>
            <span className="text-xs text-[#4e5d61]">
              {doc.page_count ? `${doc.page_count} page(s)` : `${doc.sheet_count || 0} sheet(s)`}
            </span>
          </div>
          <div className="p-4">
            {isPdf ? (
              <iframe
                title={`Preview of ${doc.original_filename}`}
                src={api.documentFileUrl(doc.id)}
                className="w-full h-[540px] rounded-xl border border-[#e6dfd3] bg-[#faf8f4]"
              />
            ) : isPreviewableImage ? (
              <div className="rounded-xl border border-[#e6dfd3] bg-[#faf8f4] p-2 flex justify-center">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={api.documentFileUrl(doc.id)}
                  alt={`Uploaded invoice ${doc.original_filename}`}
                  className="max-h-[540px] w-auto object-contain rounded-lg"
                />
              </div>
            ) : detail.sheets.length > 0 ? (
              <div className="space-y-4 max-h-[540px] overflow-auto">
                {detail.sheets.map((sh) => (
                  <div key={sh.sheet_name} className="border border-[#e6dfd3] rounded-xl overflow-hidden">
                    <div className="px-3 py-2 bg-[#f3efe8] text-xs font-bold text-[#1c282b] flex justify-between">
                      <span>Sheet: {sh.sheet_name}</span>
                      <span>{sh.row_count} row(s)</span>
                    </div>
                    {sh.warnings_json.length > 0 && (
                      <div className="px-3 py-1.5 bg-[#fef3c7] text-[11px] text-[#92400e]">
                        {sh.warnings_json.join(" · ")}
                      </div>
                    )}
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs border-collapse">
                        <thead>
                          <tr className="bg-[#faf8f4] border-b border-[#e6dfd3]">
                            {sh.headers_json.map((h) => (
                              <th key={h} className="px-2.5 py-1.5 text-left font-semibold text-[#4e5d61] whitespace-nowrap">
                                {h}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#efeae0]">
                          {sh.sample_rows_json.slice(0, 12).map((row, idx) => (
                            <tr key={idx}>
                              {sh.headers_json.map((h) => (
                                <td key={h} className="px-2.5 py-1.5 whitespace-nowrap text-[#1c282b]">
                                  {row[h] ?? "—"}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="p-6 text-center text-sm text-[#4e5d61] bg-[#faf8f4] rounded-xl">
                Inline preview is not available for this format. Use the Source File button above to download.
              </div>
            )}
          </div>
        </section>

        {/* Right: Structured Review, Evidence & Audit Tabs */}
        <section className="xl:col-span-7 rounded-2xl border border-[#e6dfd3] bg-white overflow-hidden">
          {/* modern-web-guidance: tabs (single-row tablist, aria-selected, border-block-end indicator) */}
          <div
            role="tablist"
            aria-label="Document inspection views"
            className="flex border-b border-[#e6dfd3] bg-[#faf8f4] px-3 overflow-x-auto"
          >
            {(
              [
                ["review", `Extracted Invoice (${result.invoices.length})`],
                ["evidence", `Pages & Evidence (${detail.pages.length || detail.sheets.length})`],
                ["audit", `Audit Trail (${detail.audit_events.length})`],
              ] as const
            ).map(([tabKey, label]) => (
              <button
                key={tabKey}
                type="button"
                role="tab"
                id={`tab-${tabKey}`}
                aria-selected={activeTab === tabKey}
                onClick={() => setActiveTab(tabKey)}
                className="px-4 py-3 text-xs sm:text-sm font-semibold whitespace-nowrap text-[#4e5d61] hover:text-[#1c282b] cursor-pointer"
              >
                {label}
              </button>
            ))}
          </div>

          <div role="tabpanel" aria-labelledby={`tab-${activeTab}`} className="p-5">
            {activeTab === "review" && (
              <div className="space-y-5">
                {result.invoices.length > 1 && (
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs font-semibold text-[#4e5d61]">Select Record:</span>
                    {result.invoices.map((inv, idx) => (
                      <button
                        key={inv.id}
                        type="button"
                        onClick={() => setSelectedInvoiceIdx(idx)}
                        className={`px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer ${
                          idx === selectedInvoiceIdx
                            ? "bg-[#0f5c5c] text-white border-[#0f5c5c]"
                            : "bg-white text-[#1c282b] border-[#d6cdc0]"
                        }`}
                      >
                        #{idx + 1}: {inv.invoice_number || "Unnamed"}
                      </button>
                    ))}
                  </div>
                )}

                {!currentInvoice ? (
                  <p className="text-sm text-[#4e5d61]">
                    No structured invoice records extracted for this document.
                  </p>
                ) : (
                  <>
                    {/* Extraction Provenance & Duplicate Status */}
                    <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-[#faf8f4] border border-[#e6dfd3] text-xs">
                      <div className="space-y-0.5">
                        <div>
                          Engine: <strong>{currentInvoice.extraction_provider}:{currentInvoice.extraction_model}</strong> · Prompt{" "}
                          <code>{currentInvoice.prompt_version}</code>
                        </div>
                        <div className="text-[#4e5d61]">
                          Source: {formatLocation(currentInvoice.source_location_json)}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={currentInvoice.duplicate_status} />
                        <StatusBadge status={currentInvoice.review_status} />
                      </div>
                    </div>

                    {/* Deterministic Validation Findings */}
                    {currentInvoice.findings.length > 0 ? (
                      <div className="space-y-2">
                        <h3 className="text-sm font-bold text-[#1c282b] flex items-center gap-2">
                          <AlertTriangle className="w-4 h-4 text-[#b45309]" aria-hidden="true" />
                          Deterministic Validation Findings ({currentInvoice.findings.length})
                        </h3>
                        <ul className="space-y-2">
                          {currentInvoice.findings.map((f) => (
                            <li
                              key={f.id}
                              className={`p-3 rounded-xl border text-xs ${
                                f.severity === "error"
                                  ? "bg-[#fef2f2] border-[#fecaca] text-[#7f1d1d]"
                                  : "bg-[#fffbeb] border-[#fde68a] text-[#78350f]"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2 font-semibold">
                                <span>{f.rule_id}</span>
                                <StatusBadge status={f.severity} />
                              </div>
                              <p className="mt-1">{f.message}</p>
                              {(f.expected || f.observed || f.difference) && (
                                <div className="mt-1.5 font-mono text-[11px] flex flex-wrap gap-x-4 gap-y-1">
                                  {f.expected && <span>Expected: {f.expected}</span>}
                                  {f.observed && <span>Observed: {f.observed}</span>}
                                  {f.difference && <span>Delta: {f.difference}</span>}
                                </div>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : (
                      <div className="p-3 rounded-xl bg-[#e6f4ee] border border-[#b7e1ce] text-xs text-[#145a3e] font-medium flex items-center gap-2">
                        <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                        All deterministic financial checks passed with zero findings.
                      </div>
                    )}

                    {/* Duplicate Evidence */}
                    {currentInvoice.duplicate_evidence_json.length > 0 && (
                      <div className="p-3 rounded-xl bg-[#fef2f2] border border-[#fca5a5] text-xs text-[#991b1b] space-y-1.5">
                        <div className="font-bold flex items-center gap-1.5">
                          <ShieldAlert className="w-4 h-4" aria-hidden="true" />
                          Duplicate Candidate Evidence ({currentInvoice.duplicate_status})
                        </div>
                        {currentInvoice.duplicate_evidence_json.map((ev, i) => (
                          <div key={i} className="bg-white/75 rounded-lg p-2">
                            <strong>{String(ev.layer)}</strong>: {String(ev.reason)}{" "}
                            {ev.matched_document_id ? (
                              <Link
                                href={`/documents/${String(ev.matched_document_id)}`}
                                className="underline font-semibold text-[#0f5c5c] ml-1"
                              >
                                Inspect matched file ({String(ev.matched_filename || "view")})
                              </Link>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Editable Invoice Form */}
                    <form onSubmit={handleSaveCorrections} className="space-y-4">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        {EDITABLE_FIELDS.map((field) => {
                          const ev = currentInvoice.field_evidence_json?.[field.key];
                          const isMissing = !formValues[field.key];
                          return (
                            <div key={field.key} className="space-y-1">
                              <div className="flex items-center justify-between">
                                <label htmlFor={`inv-${field.key}`} className="text-xs font-semibold text-[#1c282b]">
                                  {field.label}
                                </label>
                                {isMissing && (
                                  <span className="text-[10px] font-semibold uppercase text-[#b45309]">Null / Missing</span>
                                )}
                              </div>
                              <span id={`hint-${field.key}`} className="block text-[11px] text-[#4e5d61]">
                                {ev ? `Evidence: ${formatLocation(ev)}` : field.hint}
                              </span>
                              <input
                                id={`inv-${field.key}`}
                                type={field.type}
                                aria-invalid="false"
                                aria-describedby={`hint-${field.key}`}
                                value={formValues[field.key] ?? ""}
                                onChange={(e) =>
                                  setFormValues((prev) => ({ ...prev, [field.key]: e.target.value }))
                                }
                                placeholder="null"
                                className={`w-full rounded-lg border px-3 py-2 text-sm ${
                                  ["subtotal", "tax", "total"].includes(field.key) ? "font-money font-semibold" : ""
                                } ${
                                  isMissing ? "border-[#fcd34d] bg-[#fffbeb]" : "border-[#d6cdc0] bg-white"
                                } focus:outline-2 focus:outline-[#0f5c5c]`}
                              />
                            </div>
                          );
                        })}
                      </div>

                      <div>
                        <label htmlFor="correction-reason" className="block text-xs font-semibold text-[#1c282b] mb-1">
                          Correction Reason (audited)
                        </label>
                        <input
                          id="correction-reason"
                          type="text"
                          value={correctionReason}
                          onChange={(e) => setCorrectionReason(e.target.value)}
                          placeholder="e.g. Verified total against scanned page 1 line items"
                          className="w-full rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-white focus:outline-2 focus:outline-[#0f5c5c]"
                        />
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#efeae0]">
                        <button
                          type="submit"
                          disabled={saving}
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] disabled:opacity-50 cursor-pointer"
                        >
                          <Save className="w-4 h-4" aria-hidden="true" />
                          Save Corrections &amp; Re-Validate
                        </button>

                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => openDecisionModal("rejected")}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-[#fca5a5] bg-[#fef2f2] text-[#991b1b] text-sm font-semibold hover:bg-[#fee2e2] cursor-pointer"
                          >
                            <XCircle className="w-4 h-4" aria-hidden="true" />
                            Reject
                          </button>
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => openDecisionModal("approved")}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#145a3e] text-white text-sm font-semibold hover:bg-[#0e442e] cursor-pointer"
                          >
                            <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                            Approve Invoice
                          </button>
                        </div>
                      </div>
                    </form>

                    {/* Line Items Table */}
                    {currentInvoice.line_items.length > 0 && (
                      <div className="pt-2">
                        <h3 className="text-sm font-bold text-[#1c282b] mb-2">
                          Extracted Line Items ({currentInvoice.line_items.length})
                        </h3>
                        <div className="overflow-x-auto border border-[#e6dfd3] rounded-xl">
                          <table className="w-full text-xs border-collapse">
                            <thead>
                              <tr className="bg-[#faf8f4] border-b border-[#e6dfd3] text-[#4e5d61]">
                                <th className="px-3 py-2 text-left">Description</th>
                                <th className="px-3 py-2 text-right">Qty</th>
                                <th className="px-3 py-2 text-right">Unit Price</th>
                                <th className="px-3 py-2 text-right">Amount</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[#efeae0]">
                              {currentInvoice.line_items.map((li) => (
                                <tr key={li.id}>
                                  <td className="px-3 py-2 text-[#1c282b]">{li.description || "—"}</td>
                                  <td className="px-3 py-2 text-right font-money">{li.quantity ?? "—"}</td>
                                  <td className="px-3 py-2 text-right font-money">{li.unit_price ?? "—"}</td>
                                  <td className="px-3 py-2 text-right font-money font-semibold">{li.amount ?? "—"}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}

                    {/* Correction History */}
                    {currentInvoice.corrections.length > 0 && (
                      <div className="pt-2">
                        <h3 className="text-sm font-bold text-[#1c282b] mb-2">
                          Manual Correction History ({currentInvoice.corrections.length})
                        </h3>
                        <ul className="space-y-1.5 text-xs">
                          {currentInvoice.corrections.map((c) => (
                            <li key={c.id} className="p-2.5 rounded-lg bg-[#faf8f4] border border-[#e6dfd3]">
                              <strong>{c.field_name}</strong>: <code>{c.original_value ?? "null"}</code> →{" "}
                              <code className="text-[#0f5c5c] font-semibold">{c.corrected_value ?? "null"}</code>{" "}
                              <span className="text-[#4e5d61]">by {c.actor}</span>
                              {c.reason && <div className="text-[#4e5d61] mt-0.5">Reason: {c.reason}</div>}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {activeTab === "evidence" && (
              <div className="space-y-4">
                {detail.pages.length > 0 ? (
                  detail.pages.map((p) => (
                    <div key={p.page_number} className="rounded-xl border border-[#e6dfd3] p-4 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-bold text-[#1c282b]">
                          Page {p.page_number} · {p.extraction_method}
                        </span>
                        <span className="text-[#4e5d61]">
                          {p.char_count} chars
                          {p.ocr_confidence != null ? ` · OCR conf ${(p.ocr_confidence * 100).toFixed(1)}% (${p.ocr_engine})` : ""}
                        </span>
                      </div>
                      {p.warnings_json.length > 0 && (
                        <div className="text-xs text-[#92400e] bg-[#fef3c7] px-2.5 py-1 rounded-lg">
                          {p.warnings_json.join(" · ")}
                        </div>
                      )}
                      <pre className="text-xs font-mono whitespace-pre-wrap bg-[#faf8f4] p-3 rounded-lg border border-[#efeae0] max-h-60 overflow-auto text-[#1c282b]">
                        {p.text_preview || "(No text extracted)"}
                      </pre>
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-[#4e5d61]">Spreadsheet rows are displayed in the left source pane.</p>
                )}
              </div>
            )}

            {activeTab === "audit" && (
              <div className="space-y-2.5">
                {detail.audit_events.map((ev) => (
                  <div key={ev.id} className="p-3 rounded-xl border border-[#e6dfd3] bg-[#faf8f4] text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-[#1c282b]">{ev.event_type}</span>
                      <span className="text-[#4e5d61]">{new Date(ev.created_at).toLocaleString()}</span>
                    </div>
                    <div className="text-[#4e5d61] mt-0.5">Actor: {ev.actor}</div>
                    <pre className="mt-1.5 text-[11px] font-mono text-[#1c282b] overflow-x-auto">
                      {JSON.stringify(ev.payload_json)}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Native <dialog> modal (modern-web-guidance: dialog — no role="dialog", no manual Esc handler) */}
      <dialog ref={decisionDialogRef} aria-labelledby="decision-dialog-title">
        <div className="p-6 space-y-4">
          <h1 id="decision-dialog-title" className="text-lg font-bold text-[#1c282b]">
            {pendingDecision === "approved" ? "Approve Invoice Record?" : "Reject Invoice Record?"}
          </h1>
          <p className="text-sm text-[#4e5d61]">
            {pendingDecision === "approved"
              ? "Recording human approval marks this invoice reviewed while preserving all historical validation findings and audit records."
              : "Rejecting flags this invoice as disputed and records your decision in the audit trail."}
          </p>
          <div>
            <label htmlFor="decision-note" className="block text-xs font-semibold text-[#1c282b] mb-1">
              Reviewer Note
            </label>
            <textarea
              id="decision-note"
              rows={3}
              value={decisionNote}
              onChange={(e) => setDecisionNote(e.target.value)}
              placeholder="Optional verification note..."
              className="w-full rounded-lg border border-[#d6cdc0] p-2.5 text-sm focus:outline-2 focus:outline-[#0f5c5c]"
            />
          </div>
          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              autoFocus
              onClick={() => decisionDialogRef.current?.close()}
              className="px-4 py-2 rounded-lg border border-[#d6cdc0] text-sm font-semibold text-[#1c282b] hover:bg-[#f3efe8] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={confirmDecision}
              className={`px-4 py-2 rounded-lg text-sm font-semibold text-white cursor-pointer ${
                pendingDecision === "approved"
                  ? "bg-[#145a3e] hover:bg-[#0e442e]"
                  : "bg-[#b91c1c] hover:bg-[#991b1b]"
              }`}
            >
              Confirm {pendingDecision === "approved" ? "Approval" : "Rejection"}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
