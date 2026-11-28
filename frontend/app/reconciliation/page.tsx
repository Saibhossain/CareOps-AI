"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { GitCompareArrows, Play, RefreshCw } from "lucide-react";
import { api, DocumentSummary, ReconciliationRun } from "@/lib/api";
import { formatLocation, StatusBadge } from "@/components/StatusBadge";

export default function ReconciliationPage() {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [runs, setRuns] = useState<ReconciliationRun[]>([]);
  const [selectedRun, setSelectedRun] = useState<ReconciliationRun | null>(null);
  const [mode, setMode] = useState<"pdf_vs_spreadsheet" | "document_vs_document">("pdf_vs_spreadsheet");
  const [leftIds, setLeftIds] = useState<string[]>([]);
  const [rightIds, setRightIds] = useState<string[]>([]);
  const [tolerance, setTolerance] = useState("0.01");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [dRes, rRes] = await Promise.all([api.listDocuments({ page_size: "100" }), api.listReconciliationRuns()]);
    setDocs(dRes.items);
    setRuns(rRes);
    if (rRes.length > 0 && !selectedRun) {
      setSelectedRun(rRes[0]);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const leftCandidates =
    mode === "pdf_vs_spreadsheet"
      ? docs.filter((d) => ["pdf", "image"].includes(d.file_category) && d.invoice_count > 0)
      : docs.filter((d) => d.invoice_count > 0);

  const rightCandidates =
    mode === "pdf_vs_spreadsheet"
      ? docs.filter((d) => ["excel", "csv"].includes(d.file_category) && d.invoice_count > 0)
      : docs.filter((d) => d.invoice_count > 0);

  function toggleId(id: string, list: string[], setter: (v: string[]) => void) {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  }

  async function handleRun(e: React.FormEvent) {
    e.preventDefault();
    if (leftIds.length === 0 || rightIds.length === 0) {
      setError("Select at least one source document on both left and right sides.");
      return;
    }
    setRunning(true);
    setError(null);
    try {
      const created = await api.createReconciliationRun({
        mode,
        left_document_ids: leftIds,
        right_document_ids: rightIds,
        tolerance,
      });
      setSelectedRun(created);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reconciliation failed.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b]">
            Cross-Document Reconciliation
          </h1>
          <p className="text-sm text-[#4e5d61] mt-1">
            Deterministic field-by-field comparison between PDF/image invoices and Excel/CSV billing ledgers (or PDF vs PDF). Source records are never auto-modified.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-[#d6cdc0] bg-white text-sm font-medium text-[#1c282b] hover:bg-[#f3efe8] cursor-pointer"
        >
          <RefreshCw className="w-4 h-4" aria-hidden="true" />
          Refresh
        </button>
      </header>

      <form onSubmit={handleRun} className="rounded-2xl border border-[#e6dfd3] bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center gap-4 justify-between">
          <div className="flex items-center gap-3">
            <span className="text-xs font-bold uppercase text-[#4e5d61]">Mode:</span>
            <label className="inline-flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="radio"
                name="recon-mode"
                checked={mode === "pdf_vs_spreadsheet"}
                onChange={() => {
                  setMode("pdf_vs_spreadsheet");
                  setLeftIds([]);
                  setRightIds([]);
                }}
              />
              <span>PDF / Image vs Excel / CSV</span>
            </label>
            <label className="inline-flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="radio"
                name="recon-mode"
                checked={mode === "document_vs_document"}
                onChange={() => {
                  setMode("document_vs_document");
                  setLeftIds([]);
                  setRightIds([]);
                }}
              />
              <span>PDF vs PDF (Document vs Document)</span>
            </label>
          </div>
          <div className="flex items-center gap-2 text-sm">
            <label htmlFor="recon-tol" className="text-xs font-semibold text-[#4e5d61]">
              Rounding Tolerance
            </label>
            <input
              id="recon-tol"
              type="text"
              value={tolerance}
              onChange={(e) => setTolerance(e.target.value)}
              className="w-20 rounded-lg border border-[#d6cdc0] px-2.5 py-1 text-sm font-money"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl border border-[#e6dfd3] bg-[#faf8f4] p-3.5">
            <div className="text-xs font-bold text-[#1c282b] mb-2">
              Left Source ({mode === "pdf_vs_spreadsheet" ? "PDF / Image Invoices" : "Primary Documents"}) — {leftIds.length} selected
            </div>
            <div className="max-h-48 overflow-auto space-y-1.5">
              {leftCandidates.length === 0 ? (
                <p className="text-xs text-[#4e5d61]">No extracted source documents available.</p>
              ) : (
                leftCandidates.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-xs p-1.5 rounded-lg hover:bg-white cursor-pointer">
                    <input
                      type="checkbox"
                      checked={leftIds.includes(d.id)}
                      onChange={() => toggleId(d.id, leftIds, setLeftIds)}
                    />
                    <span className="truncate font-medium text-[#1c282b]">{d.original_filename}</span>
                    <span className="text-[#4e5d61] ml-auto shrink-0">({d.invoice_count})</span>
                  </label>
                ))
              )}
            </div>
          </div>

          <div className="rounded-xl border border-[#e6dfd3] bg-[#faf8f4] p-3.5">
            <div className="text-xs font-bold text-[#1c282b] mb-2">
              Right Target ({mode === "pdf_vs_spreadsheet" ? "Excel / CSV Ledgers" : "Comparison Documents"}) — {rightIds.length} selected
            </div>
            <div className="max-h-48 overflow-auto space-y-1.5">
              {rightCandidates.length === 0 ? (
                <p className="text-xs text-[#4e5d61]">No extracted comparison documents available.</p>
              ) : (
                rightCandidates.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-xs p-1.5 rounded-lg hover:bg-white cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rightIds.includes(d.id)}
                      onChange={() => toggleId(d.id, rightIds, setRightIds)}
                    />
                    <span className="truncate font-medium text-[#1c282b]">{d.original_filename}</span>
                    <span className="text-[#4e5d61] ml-auto shrink-0">({d.invoice_count})</span>
                  </label>
                ))
              )}
            </div>
          </div>
        </div>

        {error && (
          <div role="alert" className="text-xs text-[#991b1b] bg-[#fee2e2] border border-[#fca5a5] rounded-lg px-3 py-2">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={running}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] disabled:opacity-50 cursor-pointer"
        >
          <Play className="w-4 h-4" aria-hidden="true" />
          {running ? "Comparing..." : "Run Reconciliation"}
        </button>
      </form>

      {/* Historical Runs & Selected Run Detail */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <aside className="lg:col-span-4 rounded-2xl border border-[#e6dfd3] bg-white p-4 space-y-2">
          <h2 className="text-sm font-bold text-[#1c282b] flex items-center gap-2">
            <GitCompareArrows className="w-4 h-4 text-[#0f5c5c]" aria-hidden="true" />
            Recent Runs ({runs.length})
          </h2>
          {runs.length === 0 ? (
            <p className="text-xs text-[#4e5d61]">No reconciliation runs yet.</p>
          ) : (
            <ul className="space-y-2">
              {runs.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedRun(r)}
                    className={`w-full text-left p-3 rounded-xl border text-xs transition-colors cursor-pointer ${
                      selectedRun?.id === r.id
                        ? "border-[#0f5c5c] bg-[#e6f2f1]"
                        : "border-[#efeae0] bg-[#faf8f4] hover:bg-white"
                    }`}
                  >
                    <div className="font-bold text-[#1c282b]">
                      {r.mode.replace(/_/g, " ")}
                    </div>
                    <div className="text-[#4e5d61] mt-1 flex flex-wrap gap-2 font-money">
                      <span className="text-[#145a3e]">✓ {r.summary.matched ?? 0}</span>
                      <span className="text-[#991b1b]">✗ {r.summary.mismatched ?? 0}</span>
                      <span className="text-[#92400e]">? {(r.summary.needs_review ?? 0) + (r.summary.missing_in_right ?? 0) + (r.summary.missing_in_left ?? 0)}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="lg:col-span-8 space-y-4">
          {selectedRun ? (
            <>
              <div className="rounded-2xl border border-[#e6dfd3] bg-white p-4 flex flex-wrap gap-4 text-xs">
                <span>Matched: <strong className="text-[#145a3e] font-money">{selectedRun.summary.matched ?? 0}</strong></span>
                <span>Mismatched: <strong className="text-[#991b1b] font-money">{selectedRun.summary.mismatched ?? 0}</strong></span>
                <span>Missing Right: <strong className="text-[#9a3412] font-money">{selectedRun.summary.missing_in_right ?? 0}</strong></span>
                <span>Missing Left: <strong className="text-[#9a3412] font-money">{selectedRun.summary.missing_in_left ?? 0}</strong></span>
                <span>Tolerance: <strong className="font-money">{selectedRun.tolerance}</strong></span>
              </div>

              {selectedRun.matches.map((m) => (
                <div key={m.id} className="rounded-2xl border border-[#e6dfd3] bg-white overflow-hidden">
                  <div className="px-4 py-3 bg-[#faf8f4] border-b border-[#e6dfd3] flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="space-y-0.5">
                      <div>
                        <strong>Left:</strong>{" "}
                        {m.left_document_id ? (
                          <Link href={`/documents/${m.left_document_id}`} className="text-[#0f5c5c] underline">
                            {formatLocation(m.left_location_json)}
                          </Link>
                        ) : (
                          "— (Missing)"
                        )}
                      </div>
                      <div>
                        <strong>Right:</strong>{" "}
                        {m.right_document_id ? (
                          <Link href={`/documents/${m.right_document_id}`} className="text-[#0f5c5c] underline">
                            {formatLocation(m.right_location_json)}
                          </Link>
                        ) : (
                          "— (Missing)"
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-[#4e5d61] font-mono">
                        score {(m.match_score * 100).toFixed(0)}% ({m.match_basis})
                      </span>
                      <StatusBadge status={m.match_status} />
                    </div>
                  </div>

                  {m.field_results.length > 0 && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs border-collapse">
                        <thead>
                          <tr className="bg-white border-b border-[#efeae0] text-[#4e5d61]">
                            <th className="px-4 py-2 text-left">Field</th>
                            <th className="px-4 py-2 text-left">Left Value</th>
                            <th className="px-4 py-2 text-left">Right Value</th>
                            <th className="px-4 py-2 text-left">Delta</th>
                            <th className="px-4 py-2 text-right">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#efeae0]">
                          {m.field_results.map((fr) => (
                            <tr
                              key={fr.field_name}
                              className={fr.status === "mismatch" ? "bg-[#fef2f2]/60" : ""}
                            >
                              <td className="px-4 py-2 font-semibold text-[#1c282b]">{fr.field_name}</td>
                              <td className="px-4 py-2 font-money">{fr.left_value ?? "—"}</td>
                              <td className="px-4 py-2 font-money">{fr.right_value ?? "—"}</td>
                              <td className="px-4 py-2 font-money text-[#991b1b]">{fr.difference ?? "—"}</td>
                              <td className="px-4 py-2 text-right">
                                <StatusBadge status={fr.status} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ))}
            </>
          ) : (
            <div className="rounded-2xl border border-dashed border-[#cfc5b5] bg-white p-10 text-center text-sm text-[#4e5d61]">
              Select documents above and click <strong>Run Reconciliation</strong> to compare side by side.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
