"""Reproducible evaluation harness producing actual measured metrics for CareOps AI."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import init_db, reset_engine
from app.main import create_app
from app.services.extraction.normalizers import normalize_invoice_number, normalize_party_name, parse_decimal_safe
from eval.generate_dataset import create_digital_pdf, generate_dataset

EVAL_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency")
NUMERIC_FIELDS = ("subtotal", "tax", "total")


def _values_match(field: str, expected, observed, tolerance: Decimal = Decimal("0.01")) -> tuple[bool, bool]:
    """Return (exact_match, tolerance_match)."""
    if expected is None and observed is None:
        return True, True
    if expected is None or observed is None:
        return False, False
    if field in NUMERIC_FIELDS:
        e_dec = parse_decimal_safe(expected)
        o_dec = parse_decimal_safe(observed)
        if e_dec is None or o_dec is None:
            return False, False
        exact = e_dec == o_dec
        within_tol = abs(e_dec - o_dec) <= tolerance
        return exact, within_tol
    if field == "invoice_number":
        m = normalize_invoice_number(str(expected)) == normalize_invoice_number(str(observed))
        return m, m
    if field in ("supplier_name", "customer_name"):
        m = normalize_party_name(str(expected)) == normalize_party_name(str(observed))
        return m, m
    m = str(expected).strip().lower() == str(observed).strip().lower()
    return m, m


def run_evaluation() -> dict:
    sample_dir = ROOT / "sample_data"
    manifest_path = generate_dataset(sample_dir)
    manifest = json.loads(manifest_path.read_text())
    cases = manifest["cases"]

    with tempfile.TemporaryDirectory(prefix="careops_eval_") as tmp:
        tmp_path = Path(tmp)
        settings = get_settings()
        settings.storage_dir = str(tmp_path / "storage")
        settings.api_auth_token = ""
        reset_engine(f"sqlite:///{tmp_path / 'eval.db'}")
        init_db()
        app = create_app()

        doc_ids_by_file: dict[str, str] = {}
        latencies_ms: list[float] = []
        per_format: dict[str, dict] = {}
        field_stats = {f: {"correct": 0, "tolerance_correct": 0, "total": 0} for f in EVAL_FIELDS}
        invoice_complete_exact = 0
        invoice_total_evaluated = 0
        valid_docs_total = 0
        valid_docs_succeeded = 0
        invalid_docs_total = 0
        invalid_docs_handled_safely = 0
        dup_tp = dup_fp = dup_fn = 0

        with TestClient(app) as client:
            for case in cases:
                fname = case["file"]
                fpath = sample_dir / fname
                fmt = case["format"]
                per_format.setdefault(fmt, {"count": 0, "succeeded": 0, "latencies_ms": []})
                per_format[fmt]["count"] += 1

                t0 = time.perf_counter()
                resp = client.post(
                    "/api/v1/documents?sync=true",
                    files=[("files", (fname, fpath.read_bytes(), "application/octet-stream"))],
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                body = resp.json()

                if not case["expect_success"]:
                    invalid_docs_total += 1
                    rejected = len(body["rejected"]) == 1
                    failed_cleanly = False
                    if body["accepted"]:
                        did = body["accepted"][0]["document_id"]
                        st = client.get(f"/api/v1/documents/{did}").json()["document"]["status"]
                        failed_cleanly = st == "failed"
                    if rejected or failed_cleanly:
                        invalid_docs_handled_safely += 1
                    per_format[fmt]["latencies_ms"].append(elapsed_ms)
                    continue

                valid_docs_total += 1
                latencies_ms.append(elapsed_ms)
                per_format[fmt]["latencies_ms"].append(elapsed_ms)

                if not body["accepted"]:
                    continue
                did = body["accepted"][0]["document_id"]
                doc_ids_by_file[fname] = did
                res = client.get(f"/api/v1/documents/{did}/result").json()
                if res["status"] in ("completed", "needs_review"):
                    valid_docs_succeeded += 1
                    per_format[fmt]["succeeded"] += 1

                # Evaluate single-invoice documents
                if "ground_truth" in case and res["invoices"]:
                    inv = res["invoices"][0]
                    gt = case["ground_truth"]
                    invoice_total_evaluated += 1
                    all_ok = True
                    for f in EVAL_FIELDS:
                        field_stats[f]["total"] += 1
                        exact, tol = _values_match(f, gt.get(f), inv.get(f))
                        if exact:
                            field_stats[f]["correct"] += 1
                        if tol:
                            field_stats[f]["tolerance_correct"] += 1
                        if not exact:
                            all_ok = False
                    if all_ok:
                        invoice_complete_exact += 1

                    # Duplicate precision/recall check
                    expected_dup = case.get("expected_duplicate")
                    obs_dup = inv.get("duplicate_status")
                    if expected_dup:
                        if obs_dup == expected_dup:
                            dup_tp += 1
                        else:
                            dup_fn += 1
                    elif obs_dup != "no_match":
                        dup_fp += 1

                # Evaluate spreadsheet / CSV multi-row ground truth
                if "ground_truth_rows" in case:
                    gt_rows = case["ground_truth_rows"]
                    obs_by_inv = {normalize_invoice_number(r.get("invoice_number")): r for r in res["invoices"]}
                    for gt in gt_rows:
                        invoice_total_evaluated += 1
                        obs = obs_by_inv.get(normalize_invoice_number(gt.get("invoice_number"))) or {}
                        all_ok = True
                        for f in EVAL_FIELDS:
                            field_stats[f]["total"] += 1
                            exact, tol = _values_match(f, gt.get(f), obs.get(f))
                            if exact:
                                field_stats[f]["correct"] += 1
                            if tol:
                                field_stats[f]["tolerance_correct"] += 1
                            if not exact:
                                all_ok = False
                        if all_ok:
                            invoice_complete_exact += 1

            # Evaluate PDF-vs-Excel reconciliation on 01 (match), 02 (mismatch), 04 (match) vs 12_billing_ledger_multisheet.xlsx
            recon_resp = client.post(
                "/api/v1/reconciliation-runs",
                json={
                    "mode": "pdf_vs_spreadsheet",
                    "left_document_ids": [
                        doc_ids_by_file["01_clean_digital_invoice.pdf"],
                        doc_ids_by_file["02_arithmetic_mismatch_digital.pdf"],
                        doc_ids_by_file["04_multipage_5pg_invoice.pdf"],
                    ],
                    "right_document_ids": [doc_ids_by_file["12_billing_ledger_multisheet.xlsx"]],
                },
            ).json()

            # Stress test: 100-page digital PDF throughput benchmark (extrapolating transparently to ~1000 pages)
            stress_pdf = tmp_path / "stress_100pages.pdf"
            create_digital_pdf(
                stress_pdf,
                {
                    "invoice_number": "INV-STRESS-100",
                    "invoice_date": "2026-03-20",
                    "supplier_name": "Scale Benchmark Supplier",
                    "customer_name": "Cottage Home Care Operations",
                    "subtotal": "50000.00",
                    "tax": "4000.00",
                    "total": "54000.00",
                    "currency": "USD",
                },
                pages=100,
            )
            t_s0 = time.perf_counter()
            s_resp = client.post(
                "/api/v1/documents?sync=true",
                files=[("files", (stress_pdf.name, stress_pdf.read_bytes(), "application/pdf"))],
            ).json()
            stress_ms = round((time.perf_counter() - t_s0) * 1000, 2)
            stress_did = s_resp["accepted"][0]["document_id"]
            stress_res = client.get(f"/api/v1/documents/{stress_did}/result").json()

    total_fields_eval = sum(v["total"] for v in field_stats.values())
    total_fields_exact = sum(v["correct"] for v in field_stats.values())
    num_total = sum(field_stats[f]["total"] for f in NUMERIC_FIELDS)
    num_exact = sum(field_stats[f]["correct"] for f in NUMERIC_FIELDS)
    num_tol = sum(field_stats[f]["tolerance_correct"] for f in NUMERIC_FIELDS)

    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(round(0.95 * (len(sorted_lat) - 1)))) if sorted_lat else 0

    results = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_version": manifest["dataset_version"],
        "hardware": f"{platform.system()} {platform.machine()} / Python {platform.python_version()}",
        "extraction_mode": "heuristic_v1 (deterministic baseline; no paid external LLM key configured) + rapidocr-onnxruntime",
        "counts": {
            "total_test_files": len(cases),
            "valid_documents": valid_docs_total,
            "valid_documents_succeeded": valid_docs_succeeded,
            "invalid_or_corrupt_documents": invalid_docs_total,
            "invalid_documents_handled_safely": invalid_docs_handled_safely,
            "invoices_evaluated": invoice_total_evaluated,
        },
        "rates": {
            "document_processing_success_rate": round(valid_docs_succeeded / max(valid_docs_total, 1), 4),
            "valid_document_failure_rate": round((valid_docs_total - valid_docs_succeeded) / max(valid_docs_total, 1), 4),
            "invalid_file_safe_isolation_rate": round(invalid_docs_handled_safely / max(invalid_docs_total, 1), 4),
            "field_level_exact_accuracy": round(total_fields_exact / max(total_fields_eval, 1), 4),
            "numeric_exact_accuracy": round(num_exact / max(num_total, 1), 4),
            "numeric_tolerance_0_01_accuracy": round(num_tol / max(num_total, 1), 4),
            "invoice_level_complete_accuracy": round(invoice_complete_exact / max(invoice_total_evaluated, 1), 4),
        },
        "latency_ms": {
            "median": round(statistics.median(sorted_lat), 2) if sorted_lat else None,
            "p95": sorted_lat[p95_idx] if sorted_lat else None,
            "min": sorted_lat[0] if sorted_lat else None,
            "max": sorted_lat[-1] if sorted_lat else None,
        },
        "per_field": {
            f: {
                "exact": v["correct"],
                "tolerance": v["tolerance_correct"],
                "total": v["total"],
                "accuracy": round(v["correct"] / max(v["total"], 1), 4),
            }
            for f, v in field_stats.items()
        },
        "per_format": {
            k: {
                "count": v["count"],
                "succeeded": v["succeeded"],
                "median_ms": round(statistics.median(v["latencies_ms"]), 2) if v["latencies_ms"] else None,
            }
            for k, v in per_format.items()
        },
        "duplicate_detection": {
            "tp": dup_tp,
            "fp": dup_fp,
            "fn": dup_fn,
            "precision": round(dup_tp / max(dup_tp + dup_fp, 1), 4),
            "recall": round(dup_tp / max(dup_tp + dup_fn, 1), 4),
        },
        "reconciliation_benchmark": {
            "summary": recon_resp["summary"],
            "expected": {"matched": 2, "mismatched": 1, "missing_in_left": 1},
            "exact_match_to_ground_truth": (
                recon_resp["summary"].get("matched") == 2
                and recon_resp["summary"].get("mismatched") == 1
                and recon_resp["summary"].get("missing_in_left") == 1
            ),
        },
        "multipage_100pg_stress": {
            "pages": stress_res["page_count"],
            "elapsed_ms": stress_ms,
            "pages_per_second": round(100 / max(stress_ms / 1000.0, 0.001), 1),
            "extracted_total": stress_res["invoices"][0]["total"] if stress_res["invoices"] else None,
        },
    }

    out_json = ROOT / "eval" / "results.json"
    out_json.write_text(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    res = run_evaluation()
    print(json.dumps(res, indent=2))
