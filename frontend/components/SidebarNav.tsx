"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  FileCheck2,
  FileText,
  GitCompareArrows,
  HeartHandshake,
  LayoutDashboard,
  Search,
  UploadCloud,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/upload", label: "Upload Batch", icon: UploadCloud },
  { href: "/documents", label: "Documents & Review", icon: FileText },
  { href: "/reconciliation", label: "Reconciliation", icon: GitCompareArrows },
  { href: "/search", label: "Search", icon: Search },
  { href: "/jobs", label: "Processing Jobs", icon: Activity },
];

export function SidebarNav() {
  const pathname = usePathname();

  return (
    <aside className="lg:w-64 lg:min-h-screen bg-[#0f4c4c] text-[#f4f7f6] flex flex-col border-b lg:border-b-0 lg:border-r border-[#0b3939] shrink-0">
      <div className="px-5 py-5 border-b border-white/10">
        <Link href="/" className="flex items-center gap-3 group">
          <div className="w-10 h-10 rounded-xl bg-[#e6f2f1] text-[#0f4c4c] flex items-center justify-center shadow-sm">
            <HeartHandshake className="w-5 h-5" aria-hidden="true" />
          </div>
          <div>
            <div className="font-bold text-base tracking-tight leading-tight">CareOps AI</div>
            <div className="text-[11px] text-[#b9d8d6] font-medium">
              Document Intelligence
            </div>
          </div>
        </Link>
      </div>

      <nav aria-label="Primary navigation" className="p-3 flex-1 flex flex-row lg:flex-col gap-1 overflow-x-auto">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium whitespace-nowrap transition-colors ${
                active
                  ? "bg-white/15 text-white shadow-xs"
                  : "text-[#cde3e1] hover:bg-white/10 hover:text-white"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="hidden lg:block p-4 m-3 rounded-xl bg-white/8 border border-white/10 text-xs text-[#cde3e1]">
        <div className="flex items-center gap-2 font-semibold text-white mb-1">
          <FileCheck2 className="w-4 h-4 text-[#8be0c9]" aria-hidden="true" />
          <span>Deterministic Guardrails</span>
        </div>
        <p className="leading-relaxed text-[11px] text-[#c1dad8]">
          Evidence-first extraction, exact Decimal arithmetic, and human sign-off for Care Guide &amp; home-care billing operations.
        </p>
      </div>
    </aside>
  );
}
