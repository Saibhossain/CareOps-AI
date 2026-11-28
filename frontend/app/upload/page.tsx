"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, FileUp, Loader2, Trash2, UploadCloud } from "lucide-react";
import { api, JobRecord, UploadResponse } from "@/lib/api";
import { formatBytes, StatusBadge } from "@/components/StatusBadge";

const ACCEPTED_EXTS = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";

export default function UploadPage() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [jobStates, setJobStates] = useState<Record<string, JobRecord>>({});

  function addFiles(fileList: FileList | null) {
    if (!fileList) return;
    const incoming = Array.from(fileList);
    setSelectedFiles((prev) => [...prev, ...incoming]);
  }

  function removeFile(idx: number) {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== idx));
  }

  async function handleUpload() {
    if (selectedFiles.length === 0) return;
    setUploading(true);
    setUploadError(null);
    try {
      const res = await api.uploadDocuments(selectedFiles);
      setResult(res);
      setSelectedFiles([]);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  // Poll active accepted jobs until terminal status
  useEffect(() => {
    if (!result || result.accepted.length === 0) return;
    const ids = result.accepted.map((a) => a.job_id);
    let active = true;

    async function poll() {
      const updates: Record<string, JobRecord> = {};
      let anyRunning = false;
      await Promise.all(
        ids.map(async (jid) => {
          try {
            const job = await api.getJob(jid);
            updates[jid] = job;
            if (!["completed", "needs_review", "failed", "cancelled"].includes(job.status)) {
              anyRunning = true;
            }
          } catch {
            // ignore transient poll error
          }
        }),
      );
      if (!active) return;
      setJobStates((prev) => ({ ...prev, ...updates }));
      if (anyRunning) {
        setTimeout(poll, 900);
      }
    }

    poll();
    return () => {
      active = false;
    };
  }, [result]);

  return (
    <div className="space-y-6 max-w-4xl">
      <header>
        <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b]">Upload Document Batch</h1>
        <p className="text-sm text-[#4e5d61] mt-1">
          Submit digital PDFs, scanned PDFs, JPG/PNG/TIFF images, Excel workbooks (.xlsx/.xls), or CSV ledgers. Each file is validated by signature and processed independently so one bad file never stops a batch.
        </p>
      </header>

      <section
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          addFiles(e.dataTransfer.files);
        }}
        className={`rounded-2xl border-2 border-dashed p-8 text-center transition-colors ${
          dragging ? "border-[#0f5c5c] bg-[#e6f2f1]" : "border-[#cfc5b5] bg-white hover:border-[#0f5c5c]/60"
        }`}
      >
        <UploadCloud className="w-10 h-10 mx-auto text-[#0f5c5c]" aria-hidden="true" />
        <h2 className="text-base font-bold text-[#1c282b] mt-3">
          Drag and drop invoices, scans, or spreadsheets
        </h2>
        <p className="text-xs text-[#4e5d61] mt-1">
          Accepted formats: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV · Max 25 MB per file · Up to 1,200 PDF pages
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPTED_EXTS}
          className="visually-hidden"
          id="careops-file-input"
          onChange={(e) => addFiles(e.target.files)}
        />
        <div className="mt-4">
          <label
            htmlFor="careops-file-input"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] cursor-pointer"
          >
            <FileUp className="w-4 h-4" aria-hidden="true" />
            Choose Files
          </label>
        </div>
      </section>

      {selectedFiles.length > 0 && (
        <section className="rounded-2xl border border-[#e6dfd3] bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#1c282b]">
              Selected Batch ({selectedFiles.length} file{selectedFiles.length === 1 ? "" : "s"})
            </h2>
            <button
              type="button"
              disabled={uploading}
              onClick={handleUpload}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] disabled:opacity-50 cursor-pointer"
            >
              {uploading ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> : <UploadCloud className="w-4 h-4" aria-hidden="true" />}
              {uploading ? "Uploading..." : "Start Processing"}
            </button>
          </div>
          <ul className="divide-y divide-[#efeae0]">
            {selectedFiles.map((f, idx) => (
              <li key={`${f.name}-${idx}`} className="py-2.5 flex items-center justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <div className="font-medium text-[#1c282b] truncate">{f.name}</div>
                  <div className="text-xs text-[#4e5d61]">{formatBytes(f.size)}</div>
                </div>
                <button
                  type="button"
                  onClick={() => removeFile(idx)}
                  aria-label={`Remove ${f.name}`}
                  className="p-1.5 rounded-lg text-[#4e5d61] hover:text-[#991b1b] hover:bg-[#fee2e2] cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {uploadError && (
        <div role="alert" className="rounded-xl border border-[#fca5a5] bg-[#fee2e2] p-4 text-sm text-[#991b1b]">
          {uploadError}
        </div>
      )}

      {result && (
        <section className="space-y-4" aria-live="polite">
          {result.accepted.length > 0 && (
            <div className="rounded-2xl border border-[#e6dfd3] bg-white p-5 space-y-3">
              <div className="flex items-center gap-2 text-[#145a3e] font-bold text-sm">
                <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                Accepted &amp; Processing ({result.accepted.length})
              </div>
              <div className="divide-y divide-[#efeae0]">
                {result.accepted.map((item) => {
                  const live = jobStates[item.job_id];
                  const st = live?.status || item.status;
                  return (
                    <div key={item.document_id} className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="min-w-0">
                        <Link href={`/documents/${item.document_id}`} className="font-semibold text-sm text-[#1c282b] hover:text-[#0f5c5c] truncate block">
                          {item.filename}
                        </Link>
                        <div className="text-xs text-[#4e5d61] mt-0.5 flex flex-wrap gap-x-3 gap-y-1">
                          <span>Stage: <strong>{live?.current_stage || "queued"}</strong></span>
                          {live?.total_duration_ms != null && (
                            <span className="font-money">{live.total_duration_ms.toFixed(0)} ms</span>
                          )}
                          {item.duplicate_file_of && (
                            <span className="text-[#92400e] font-semibold">Exact file checksum duplicate detected</span>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-3 shrink-0">
                        <StatusBadge status={st} />
                        <Link
                          href={`/documents/${item.document_id}`}
                          className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-[#e6f2f1] text-[#0f5c5c] hover:bg-[#d1e7e5]"
                        >
                          Open Review
                        </Link>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {result.rejected.length > 0 && (
            <div className="rounded-2xl border border-[#fca5a5] bg-[#fef2f2] p-5 space-y-2">
              <div className="flex items-center gap-2 text-[#991b1b] font-bold text-sm">
                <AlertTriangle className="w-4 h-4" aria-hidden="true" />
                Rejected at Admission Control ({result.rejected.length})
              </div>
              <ul className="space-y-2 text-xs text-[#7f1d1d]">
                {result.rejected.map((r, i) => (
                  <li key={`${r.filename}-${i}`} className="p-2.5 rounded-lg bg-white/80 border border-[#fecaca]">
                    <strong>{r.filename}</strong> ({r.error_code}): {r.message}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
