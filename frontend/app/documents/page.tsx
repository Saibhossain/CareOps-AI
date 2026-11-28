"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Filter, RefreshCw, UploadCloud } from "lucide-react";
import { api, DocumentSummary } from "@/lib/api";
import { formatBytes, StatusBadge } from "@/components/StatusBadge";

export default function DocumentsPage() {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [query, setQuery] = useState("");

  async function load() {
    setLoading(true);
    try {
      const params: Record<string, string> = {};
      if (statusFilter) params.status = statusFilter;
      if (categoryFilter) params.file_category = categoryFilter;
      if (query.trim()) params.q = query.trim();
      const res = await api.listDocuments(params);
      setDocs(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, categoryFilter]);

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b]">Documents &amp; Review</h1>
          <p className="text-sm text-[#4e5d61] mt-1">
            Inspect extracted invoices, verify deterministic validation findings, and approve or correct records.
          </p>
        </div>
        <Link
          href="/upload"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444]"
        >
          <UploadCloud className="w-4 h-4" aria-hidden="true" />
          Upload Files
        </Link>
      </header>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          load();
        }}
        className="rounded-2xl border border-[#e6dfd3] bg-white p-4 flex flex-wrap items-end gap-3"
      >
        <div className="flex-1 min-w-[200px]">
          <label htmlFor="doc-search" className="block text-xs font-semibold text-[#4e5d61] mb-1">
            Filename
          </label>
          <input
            id="doc-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by filename..."
            className="w-full rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-[#faf8f4] focus:bg-white focus:outline-2 focus:outline-[#0f5c5c]"
          />
        </div>
        <div>
          <label htmlFor="doc-status" className="block text-xs font-semibold text-[#4e5d61] mb-1">
            Status
          </label>
          <select
            id="doc-status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-[#faf8f4]"
          >
            <option value="">All statuses</option>
            <option value="needs_review">Needs Review</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="queued">Queued</option>
          </select>
        </div>
        <div>
          <label htmlFor="doc-cat" className="block text-xs font-semibold text-[#4e5d61] mb-1">
            Format
          </label>
          <select
            id="doc-cat"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-[#faf8f4]"
          >
            <option value="">All formats</option>
            <option value="pdf">PDF</option>
            <option value="image">Image (JPG/PNG/TIFF)</option>
            <option value="excel">Excel (XLSX/XLS)</option>
            <option value="csv">CSV</option>
          </select>
        </div>
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] cursor-pointer"
        >
          <Filter className="w-4 h-4" aria-hidden="true" />
          Apply
        </button>
        <button
          type="button"
          onClick={load}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#d6cdc0] bg-white text-sm text-[#1c282b] hover:bg-[#f3efe8] cursor-pointer"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
        </button>
      </form>

      <section className="rounded-2xl border border-[#e6dfd3] bg-white overflow-hidden">
        <div className="px-5 py-3 border-b border-[#efeae0] text-xs font-semibold text-[#4e5d61]">
          Showing {docs.length} of {total} document(s)
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="bg-[#faf8f4] border-b border-[#e6dfd3] text-xs uppercase tracking-wide text-[#4e5d61]">
                <th className="px-5 py-3 font-semibold">Document</th>
                <th className="px-4 py-3 font-semibold">Format</th>
                <th className="px-4 py-3 font-semibold">Pipeline Status</th>
                <th className="px-4 py-3 font-semibold">Review</th>
                <th className="px-4 py-3 font-semibold">Records / Errors</th>
                <th className="px-5 py-3 font-semibold text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#efeae0]">
              {docs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center text-[#4e5d61]">
                    {loading ? "Loading documents..." : "No matching documents found."}
                  </td>
                </tr>
              ) : (
                docs.map((d) => (
                  <tr key={d.id} className="hover:bg-[#faf8f4]/70">
                    <td className="px-5 py-3.5 max-w-xs">
                      <Link href={`/documents/${d.id}`} className="font-semibold text-[#1c282b] hover:text-[#0f5c5c] block truncate">
                        {d.original_filename}
                      </Link>
                      <div className="text-xs text-[#4e5d61] mt-0.5">
                        {formatBytes(d.file_size_bytes)}
                        {d.page_count ? ` · ${d.page_count} pg` : ""}
                        {d.sheet_count ? ` · ${d.sheet_count} sheet(s)` : ""}
                      </div>
                      {d.error_message && (
                        <div className="text-xs text-[#991b1b] mt-1 truncate">{d.error_message}</div>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      <span className="px-2 py-0.5 rounded-md bg-[#f3efe8] text-xs font-mono uppercase text-[#1c282b]">
                        {d.file_extension}
                      </span>
                    </td>
                    <td className="px-4 py-3.5">
                      <StatusBadge status={d.status} />
                    </td>
                    <td className="px-4 py-3.5">
                      <StatusBadge status={d.review_status} />
                    </td>
                    <td className="px-4 py-3.5 font-money text-xs text-[#4e5d61]">
                      <div>{d.invoice_count} invoice(s)</div>
                      {d.finding_error_count > 0 && (
                        <div className="text-[#991b1b] font-semibold">{d.finding_error_count} error finding(s)</div>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <Link
                        href={`/documents/${d.id}`}
                        className="inline-flex items-center px-3 py-1.5 rounded-lg bg-[#e6f2f1] text-[#0f5c5c] text-xs font-semibold hover:bg-[#d1e7e5]"
                      >
                        Review
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
