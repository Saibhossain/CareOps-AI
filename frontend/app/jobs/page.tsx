"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, RotateCcw } from "lucide-react";
import { api, JobRecord } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

const STAGES = ["validating_file", "parsing", "extracting", "validating_data", "indexing"];

export default function JobsPage() {
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("");
  const [busyDoc, setBusyDoc] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    try {
      const res = await api.listJobs(statusFilter || undefined);
      setJobs(res.items);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  async function retryDoc(docId: string) {
    setBusyDoc(docId);
    try {
      await api.reprocessDocument(docId);
      setTimeout(load, 900);
    } finally {
      setBusyDoc(null);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b]">Background Processing Jobs</h1>
          <p className="text-sm text-[#4e5d61] mt-1">
            Stage-by-stage execution history, latency timings, error isolation, and idempotent reprocessing.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <select
            aria-label="Filter jobs by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-white"
          >
            <option value="">All job states</option>
            <option value="completed">Completed</option>
            <option value="needs_review">Needs Review</option>
            <option value="failed">Failed</option>
            <option value="queued">Queued</option>
          </select>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-[#d6cdc0] bg-white text-sm font-medium hover:bg-[#f3efe8] cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </header>

      <div className="space-y-3">
        {jobs.length === 0 ? (
          <div className="rounded-2xl border border-[#e6dfd3] bg-white p-10 text-center text-sm text-[#4e5d61]">
            {loading ? "Loading jobs..." : "No processing jobs recorded yet."}
          </div>
        ) : (
          jobs.map((job) => (
            <article key={job.id} className="rounded-2xl border border-[#e6dfd3] bg-white p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <Link href={`/documents/${job.document_id}`} className="font-bold text-sm text-[#1c282b] hover:text-[#0f5c5c]">
                    {job.original_filename || job.document_id}
                  </Link>
                  <div className="text-xs text-[#4e5d61] mt-0.5 font-mono">
                    Job {job.id.slice(0, 8)} · Attempt {job.attempt_count}/{job.max_attempts}
                    {job.total_duration_ms != null ? ` · Total ${job.total_duration_ms.toFixed(0)} ms` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2.5">
                  <StatusBadge status={job.status} />
                  <button
                    type="button"
                    disabled={busyDoc === job.document_id}
                    onClick={() => retryDoc(job.document_id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#0f5c5c] text-[#0f5c5c] text-xs font-semibold hover:bg-[#e6f2f1] cursor-pointer"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    Reprocess
                  </button>
                </div>
              </div>

              {/* Stage Timing Chips */}
              <div className="flex flex-wrap gap-2">
                {STAGES.map((st) => {
                  const ms = job.stage_timings_ms?.[st];
                  const failedHere = job.error_stage === st;
                  return (
                    <div
                      key={st}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-mono border ${
                        failedHere
                          ? "bg-[#fee2e2] border-[#fca5a5] text-[#991b1b]"
                          : ms !== undefined
                            ? "bg-[#e6f4ee] border-[#b7e1ce] text-[#145a3e]"
                            : "bg-[#faf8f4] border-[#e6dfd3] text-[#4e5d61]"
                      }`}
                    >
                      {st}: {ms !== undefined ? `${ms.toFixed(0)}ms` : failedHere ? "failed" : "—"}
                    </div>
                  );
                })}
              </div>

              {job.error_message && (
                <div className="text-xs text-[#991b1b] bg-[#fef2f2] border border-[#fecaca] rounded-lg px-3 py-2">
                  <strong>{job.error_code}</strong> (stage: {job.error_stage}): {job.error_message}
                </div>
              )}
            </article>
          ))
        )}
      </div>
    </div>
  );
}
