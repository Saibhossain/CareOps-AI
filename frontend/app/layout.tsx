import type { Metadata } from "next";
import "./globals.css";
import { SidebarNav } from "@/components/SidebarNav";

export const metadata: Metadata = {
  title: "CareOps AI — Document Intelligence & Financial Reconciliation",
  description:
    "AI-assisted document ingestion, OCR, deterministic financial validation, PDF-to-Excel reconciliation, and auditable human review for healthcare back-office operations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen antialiased font-sans" suppressHydrationWarning>
        <div className="min-h-screen flex flex-col lg:flex-row">
          <SidebarNav />
          <main className="flex-1 min-w-0 px-4 py-6 sm:px-6 lg:px-8 max-w-[1440px] w-full mx-auto">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
