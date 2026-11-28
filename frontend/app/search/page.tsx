"use client";

import { useState } from "react";
import Link from "next/link";
import { Info, Search as SearchIcon } from "lucide-react";
import { api, SearchResponse } from "@/lib/api";
import { formatLocation, StatusBadge } from "@/components/StatusBadge";

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState<"keyword" | "semantic" | "hybrid">("keyword");
  const [supplier, setSupplier] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [currency, setCurrency] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [amountMin, setAmountMin] = useState("");
  const [amountMax, setAmountMax] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [loading, setLoading] = useState(false);
  const [res, setRes] = useState<SearchResponse | null>(null);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      const data = await api.search({
        q,
        mode,
        supplier,
        invoice_number: invoiceNumber,
        currency,
        date_from: dateFrom,
        date_to: dateTo,
        amount_min: amountMin,
        amount_max: amountMax,
        review_status: reviewStatus,
      });
      setRes(data);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl sm:text-3xl font-bold text-[#1c282b]">Document &amp; Invoice Search</h1>
        <p className="text-sm text-[#4e5d61] mt-1">
          Query across invoice metadata and extracted text using exact keyword filters or chunked semantic similarity.
        </p>
      </header>

      <form onSubmit={handleSearch} className="rounded-2xl border border-[#e6dfd3] bg-white p-5 space-y-4">
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="flex-1">
            <label htmlFor="search-q" className="block text-xs font-semibold text-[#4e5d61] mb-1">
              Query
            </label>
            <input
              id="search-q"
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search invoice numbers, suppliers, home health aide services, billing notes..."
              className="w-full rounded-lg border border-[#d6cdc0] px-3.5 py-2.5 text-sm bg-[#faf8f4] focus:bg-white focus:outline-2 focus:outline-[#0f5c5c]"
            />
          </div>
          <div>
            <label htmlFor="search-mode" className="block text-xs font-semibold text-[#4e5d61] mb-1">
              Search Mode
            </label>
            <select
              id="search-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "keyword" | "semantic" | "hybrid")}
              className="rounded-lg border border-[#d6cdc0] px-3 py-2.5 text-sm bg-[#faf8f4]"
            >
              <option value="keyword">Keyword (Exact Baseline)</option>
              <option value="semantic">Semantic (Vector Chunks)</option>
              <option value="hybrid">Hybrid (Keyword + Semantic)</option>
            </select>
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#0f5c5c] text-white text-sm font-semibold hover:bg-[#0b4444] cursor-pointer"
            >
              <SearchIcon className="w-4 h-4" aria-hidden="true" />
              {loading ? "Searching..." : "Search"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-2 border-t border-[#efeae0]">
          <FilterInput label="Supplier" id="f-supp" value={supplier} onChange={setSupplier} placeholder="e.g. Harbor Medical" />
          <FilterInput label="Invoice Number" id="f-inv" value={invoiceNumber} onChange={setInvoiceNumber} placeholder="e.g. INV-2026-101" />
          <FilterInput label="Currency" id="f-cur" value={currency} onChange={setCurrency} placeholder="USD, EUR, BDT" />
          <div>
            <label htmlFor="f-rev" className="block text-xs font-semibold text-[#4e5d61] mb-1">
              Review Status
            </label>
            <select
              id="f-rev"
              value={reviewStatus}
              onChange={(e) => setReviewStatus(e.target.value)}
              className="w-full rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-[#faf8f4]"
            >
              <option value="">Any</option>
              <option value="pending_review">Pending Review</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
          <FilterInput label="Date From" id="f-df" type="date" value={dateFrom} onChange={setDateFrom} />
          <FilterInput label="Date To" id="f-dt" type="date" value={dateTo} onChange={setDateTo} />
          <FilterInput label="Min Total" id="f-amin" value={amountMin} onChange={setAmountMin} placeholder="0.00" />
          <FilterInput label="Max Total" id="f-amax" value={amountMax} onChange={setAmountMax} placeholder="10000.00" />
        </div>
      </form>

      {res && (
        <section className="space-y-4">
          {res.semantic_note && (
            <div className="rounded-xl border border-[#b8dad8] bg-[#e6f2f1] px-4 py-3 text-xs text-[#0f5c5c] flex items-center gap-2">
              <Info className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{res.semantic_note}</span>
            </div>
          )}

          <div className="text-xs font-semibold text-[#4e5d61]">
            Found {res.total} result(s) in <strong>{res.mode}</strong> mode
          </div>

          {res.items.length === 0 ? (
            <div className="rounded-2xl border border-[#e6dfd3] bg-white p-10 text-center text-sm text-[#4e5d61]">
              No matching records found. Try broadening your query or switching to hybrid mode.
            </div>
          ) : (
            <div className="space-y-3">
              {res.items.map((item, idx) => (
                <article
                  key={`${item.document_id}-${item.invoice_id || idx}`}
                  className="rounded-2xl border border-[#e6dfd3] bg-white p-4 space-y-2 hover:border-[#0f5c5c]/50 transition-colors"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <Link
                        href={`/documents/${item.document_id}`}
                        className="font-bold text-sm text-[#0f5c5c] hover:underline"
                      >
                        {item.invoice_number ? `${item.invoice_number} — ` : ""}
                        {item.original_filename}
                      </Link>
                      <div className="text-xs text-[#4e5d61] mt-0.5">
                        {item.supplier_name || "Unknown supplier"}
                        {item.customer_name ? ` → ${item.customer_name}` : ""}
                        {item.invoice_date ? ` · ${item.invoice_date}` : ""}
                      </div>
                    </div>
                    <div className="flex items-center gap-2.5">
                      {item.total && (
                        <span className="font-money font-bold text-sm text-[#1c282b]">
                          {item.currency ? `${item.currency} ` : ""}
                          {item.total}
                        </span>
                      )}
                      <StatusBadge status={item.review_status} />
                      <span className="text-[11px] font-mono text-[#4e5d61]">
                        score {item.score.toFixed(2)}
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-[#4e5d61] bg-[#faf8f4] p-2.5 rounded-lg font-mono leading-relaxed">
                    {item.snippet}
                  </p>
                  <div className="text-[11px] text-[#4e5d61]">
                    Source citation: <strong>{formatLocation(item.source_location)}</strong>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function FilterInput({
  label,
  id,
  value,
  onChange,
  placeholder,
  type = "text",
}: {
  label: string;
  id: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-xs font-semibold text-[#4e5d61] mb-1">
        {label}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full rounded-lg border border-[#d6cdc0] px-3 py-2 text-sm bg-[#faf8f4] focus:bg-white"
      />
    </div>
  );
}
