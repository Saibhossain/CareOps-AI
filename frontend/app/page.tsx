"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  FileText,
  GitCompareArrows,
  RefreshCw,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { api, DashboardSummary, HealthResponse } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function DashboardPage() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [sum, hlth] = await Promise.all([api.dashboard(), api.health()]);
      setSummary(sum);
      setHealth(hlth);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to CareOps AI backend.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[#0f5c5c]">
            Care Guide &amp; Home-Care Financial Operations
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b] mt-1">
            Operations Dashboard
          </h1>
          <p className="text-sm text-[#4e5d61] mt-1">
            Monitor multi-format ingestion, deterministic validation alerts, review queues, and reconciliation activity.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-[#d6cdc0] bg-white text-sm font-medium text-[#1c282b] hover:bg-[#f3efe8] transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </button>
          <Link
            href="/reconciliation"
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-[#0f5c5c] text-[#0f5c5c] bg-white text-sm font-semibold hover:bg-[#e6f2f1] transition-colors"
          >
            <GitCompareArrows className="w-4 h-4" aria-hidden="true" />
            Reconcile
          </Link>
          <Link
            href="/upload"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] transition-colors shadow-xs"
          >
            <UploadCloud className="w-4 h-4" aria-hidden="true" />
            Upload Documents
          </Link>
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-xl border border-[#fca5a5] bg-[#fee2e2] p-4 text-sm text-[#991b1b] flex items-start gap-3">
          <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold">Backend Connection Unavailable</div>
            <p className="mt-0.5">{error} — Ensure the FastAPI server is running on port 8000.</p>
          </div>
        </div>
      )}

      {health && (
        <section
          aria-label="System health"
          className="rounded-xl border border-[#e6dfd3] bg-white px-4 py-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#4e5d61]"
        >
          <span className="inline-flex items-center gap-1.5 font-semibold text-[#145a3e]">
            <ShieldCheck className="w-4 h-4" aria-hidden="true" />
            API: {health.status.toUpperCase()}
          </span>
          <span>DB: <strong className="text-[#1c282b]">{health.database}</strong></span>
          <span>OCR: <strong className="text-[#1c282b]">{health.ocr.configured} ({health.ocr.rapidocr})</strong></span>
          <span>Extractor: <strong className="text-[#1c282b]">{health.extraction_provider}</strong></span>
          <span>Queue: <strong className="text-[#1c282b]">{health.queue_backend}</strong></span>
        </section>
      )}

      {summary && (
        <>
          <section aria-label="Key metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              label="Processed Documents"
              value={summary.total_documents}
              sub={`${summary.total_invoices} extracted invoice record(s)`}
              icon={<FileText className="w-5 h-5 text-[#0f5c5c]" aria-hidden="true" />}
            />
            <MetricCard
              label="Awaiting Human Review"
              value={summary.needs_review_count}
              sub={`${summary.validation_error_count} deterministic finding error(s)`}
              accent={summary.needs_review_count > 0 ? "amber" : "teal"}
              icon={<AlertCircle className="w-5 h-5 text-[#b45309]" aria-hidden="true" />}
            />
            <MetricCard
              label="Human Approved"
              value={summary.approved_invoices}
              sub={`${summary.reconciliation_runs} reconciliation run(s)`}
              accent="green"
              icon={<CheckCircle2 className="w-5 h-5 text-[#145a3e]" aria-hidden="true" />}
            />
            <MetricCard
              label="Failed / Median Latency"
              value={summary.failed_documents}
              sub={
                summary.median_processing_ms !== null
                  ? `Median ${summary.median_processing_ms.toFixed(0)} ms · ${summary.duplicate_candidates} dup candidate(s)`
                  : "No completed jobs yet"
              }
              accent={summary.failed_documents > 0 ? "rose" : "teal"}
              icon={<Clock className="w-5 h-5 text-[#0f5c5c]" aria-hidden="true" />}
            />
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <section className="lg:col-span-2 rounded-2xl border border-[#e6dfd3] bg-white p-5">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-base font-bold text-[#1c282b]">Human Review Queue</h2>
                  <p className="text-xs text-[#4e5d61]">
                    Flagged records requiring human verification before approval.
                  </p>
                </div>
                <Link href="/documents?status=needs_review" className="text-xs font-semibold text-[#0f5c5c] hover:underline inline-flex items-center gap-1">
                  View all <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                </Link>
              </div>
              {summary.review_queue.length === 0 ? (
                <div className="py-10 text-center text-sm text-[#4e5d61] bg-[#faf8f4] rounded-xl border border-dashed border-[#d6cdc0]">
                  No documents currently flagged for review. Upload invoices or spreadsheets to start.
                </div>
              ) : (
                <div className="divide-y divide-[#efeae0]">
                  {summary.review_queue.map((item) => (
                    <div key={item.document_id} className="py-3 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <Link
                          href={`/documents/${item.document_id}`}
                          className="font-semibold text-sm text-[#1c282b] hover:text-[#0f5c5c] truncate block"
                        >
                          {item.original_filename}
                        </Link>
                        <div className="text-xs text-[#4e5d61] mt-0.5 uppercase tracking-wide">
                          {item.file_category}
                        </div>
                      </div>
                      <div className="flex items-center gap-3 shrink-0">
                        <StatusBadge status={item.review_status} />
                        <Link
                          href={`/documents/${item.document_id}`}
                          className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-[#e6f2f1] text-[#0f5c5c] hover:bg-[#d1e7e5]"
                        >
                          Inspect
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <div className="space-y-6">
              <section className="rounded-2xl border border-[#e6dfd3] bg-white p-5">
                <h2 className="text-base font-bold text-[#1c282b] mb-3 flex items-center gap-2">
                  <FileSpreadsheet className="w-4 h-4 text-[#0f5c5c]" aria-hidden="true" />
                  Document Formats
                </h2>
                {Object.keys(summary.category_breakdown).length === 0 ? (
                  <p className="text-sm text-[#4e5d61]">No files ingested yet.</p>
                ) : (
                  <ul className="space-y-2.5 text-sm">
                    {Object.entries(summary.category_breakdown).map(([cat, count]) => (
                      <li key={cat} className="flex items-center justify-between">
                        <span className="capitalize text-[#4e5d61] font-medium">{cat}</span>
                        <span className="font-money font-bold text-[#1c282b] px-2.5 py-0.5 rounded-md bg-[#f3efe8]">
                          {count}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-2xl border border-[#e6dfd3] bg-white p-5">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="text-base font-bold text-[#1c282b]">Recent Failures</h2>
                  <Link href="/jobs" className="text-xs font-semibold text-[#0f5c5c] hover:underline">
                    Jobs
                  </Link>
                </div>
                {summary.recent_failures.length === 0 ? (
                  <p className="text-sm text-[#4e5d61]">Zero failed documents.</p>
                ) : (
                  <ul className="space-y-3">
                    {summary.recent_failures.map((f) => (
                      <li key={f.document_id} className="p-3 rounded-xl bg-[#fef2f2] border border-[#fecaca] text-xs">
                        <Link href={`/documents/${f.document_id}`} className="font-semibold text-[#991b1b] hover:underline block truncate">
                          {f.original_filename}
                        </Link>
                        <p className="text-[#7f1d1d] mt-1">{f.error_message || f.error_code}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function MetricCard({
  label,
  value,
  sub,
  icon,
  accent = "teal",
}: {
  label: string;
  value: number;
  sub: string;
  icon: React.ReactNode;
  accent?: "teal" | "amber" | "green" | "rose";
}) {
  const ring =
    accent === "amber"
      ? "border-t-[#d97706]"
      : accent === "green"
        ? "border-t-[#145a3e]"
        : accent === "rose"
          ? "border-t-[#b91c1c]"
          : "border-t-[#0f5c5c]";
  return (
    <div className={`rounded-2xl border border-[#e6dfd3] border-t-4 ${ring} bg-white p-5 shadow-2xs`}>
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-[#4e5d61]">{label}</span>
        {icon}
      </div>
      <div className="text-3xl font-bold text-[#1c282b] mt-2 font-money">{value}</div>
      <p className="text-xs text-[#4e5d61] mt-1">{sub}</p>
    </div>
  );
}
