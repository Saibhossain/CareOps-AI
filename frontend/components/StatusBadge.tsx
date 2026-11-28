"use client";

import { AlertTriangle, CheckCircle2, Clock, ShieldAlert, XCircle } from "lucide-react";

const STYLES: Record<string, { bg: string; text: string; border: string; label?: string }> = {
  completed: { bg: "bg-[#e6f4ee]", text: "text-[#145a3e]", border: "border-[#b7e1ce]", label: "Completed" },
  approved: { bg: "bg-[#e6f4ee]", text: "text-[#145a3e]", border: "border-[#b7e1ce]", label: "Approved" },
  matched: { bg: "bg-[#e6f4ee]", text: "text-[#145a3e]", border: "border-[#b7e1ce]", label: "Matched" },
  match: { bg: "bg-[#e6f4ee]", text: "text-[#145a3e]", border: "border-[#b7e1ce]", label: "Match" },
  ready_for_approval: {
    bg: "bg-[#e6f2f1]",
    text: "text-[#0f5c5c]",
    border: "border-[#b8dad8]",
    label: "Ready for Approval",
  },
  needs_review: { bg: "bg-[#fef3c7]", text: "text-[#92400e]", border: "border-[#fcd34d]", label: "Needs Review" },
  pending_review: { bg: "bg-[#fef3c7]", text: "text-[#92400e]", border: "border-[#fcd34d]", label: "Pending Review" },
  possible_duplicate: {
    bg: "bg-[#fef3c7]",
    text: "text-[#92400e]",
    border: "border-[#fcd34d]",
    label: "Possible Duplicate",
  },
  warning: { bg: "bg-[#fef3c7]", text: "text-[#92400e]", border: "border-[#fcd34d]", label: "Warning" },
  failed: { bg: "bg-[#fee2e2]", text: "text-[#991b1b]", border: "border-[#fca5a5]", label: "Failed" },
  rejected: { bg: "bg-[#fee2e2]", text: "text-[#991b1b]", border: "border-[#fca5a5]", label: "Rejected" },
  error: { bg: "bg-[#fee2e2]", text: "text-[#991b1b]", border: "border-[#fca5a5]", label: "Error" },
  mismatched: { bg: "bg-[#fee2e2]", text: "text-[#991b1b]", border: "border-[#fca5a5]", label: "Mismatched" },
  mismatch: { bg: "bg-[#fee2e2]", text: "text-[#991b1b]", border: "border-[#fca5a5]", label: "Mismatch" },
  confirmed_duplicate: {
    bg: "bg-[#fee2e2]",
    text: "text-[#991b1b]",
    border: "border-[#fca5a5]",
    label: "Confirmed Duplicate",
  },
  missing_in_left: {
    bg: "bg-[#ffedd5]",
    text: "text-[#9a3412]",
    border: "border-[#fdba74]",
    label: "Missing Left",
  },
  missing_in_right: {
    bg: "bg-[#ffedd5]",
    text: "text-[#9a3412]",
    border: "border-[#fdba74]",
    label: "Missing Right",
  },
  queued: { bg: "bg-[#eef2f5]", text: "text-[#334155]", border: "border-[#cbd5e1]", label: "Queued" },
  parsing: { bg: "bg-[#e0f2fe]", text: "text-[#075985]", border: "border-[#7dd3fc]", label: "Parsing" },
  ocr: { bg: "bg-[#e0f2fe]", text: "text-[#075985]", border: "border-[#7dd3fc]", label: "OCR" },
  extracting: { bg: "bg-[#e0f2fe]", text: "text-[#075985]", border: "border-[#7dd3fc]", label: "Extracting" },
  validating_data: { bg: "bg-[#e0f2fe]", text: "text-[#075985]", border: "border-[#7dd3fc]", label: "Validating" },
  indexing: { bg: "bg-[#e0f2fe]", text: "text-[#075985]", border: "border-[#7dd3fc]", label: "Indexing" },
  no_match: { bg: "bg-[#f3f4f6]", text: "text-[#4b5563]", border: "border-[#d1d5db]", label: "Unique" },
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const key = (status || "unknown").toLowerCase();
  const cfg = STYLES[key] || {
    bg: "bg-[#f3f4f6]",
    text: "text-[#374151]",
    border: "border-[#d1d5db]",
  };
  const text = label || cfg.label || status.replace(/_/g, " ");

  const Icon =
    key === "approved" || key === "completed" || key === "matched" || key === "match"
      ? CheckCircle2
      : key === "failed" || key === "rejected" || key === "error" || key === "mismatched" || key === "mismatch"
        ? XCircle
        : key === "confirmed_duplicate"
          ? ShieldAlert
          : key.includes("review") || key.includes("warning") || key.includes("duplicate") || key.includes("missing")
            ? AlertTriangle
            : Clock;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cfg.bg} ${cfg.text} ${cfg.border}`}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatLocation(loc?: Record<string, unknown> | null): string {
  if (!loc) return "—";
  const parts: string[] = [];
  if (loc.filename) parts.push(String(loc.filename));
  if (loc.page) parts.push(`Page ${loc.page}`);
  if (loc.sheet) parts.push(`Sheet "${loc.sheet}"`);
  if (loc.row) parts.push(`Row ${loc.row}`);
  if (loc.cell) parts.push(`Cell ${loc.cell}`);
  return parts.length ? parts.join(" · ") : "—";
}
