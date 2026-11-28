"""End-to-end REST API integration tests: upload, review, corrections, reconciliation, search, reprocess, auth."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.generate_dataset import (
    create_digital_pdf,
    create_multisheet_xlsx,
)

from app.core.config import get_settings
from app.core.database import init_db, reset_engine
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    settings = get_settings()
    orig_db = settings.database_url
    orig_storage = settings.storage_dir
    orig_token = settings.api_auth_token

    settings.storage_dir = str(tmp_path / "storage")
    settings.api_auth_token = ""
    reset_engine(f"sqlite:///{tmp_path / 'test_careops.db'}")
    init_db()

    app = create_app()
    with TestClient(app) as tc:
        yield tc

    settings.storage_dir = orig_storage
    settings.api_auth_token = orig_token
    reset_engine(orig_db)


def test_full_upload_validate_correct_approve_reconcile_search_reprocess(client: TestClient, tmp_path: Path):
    # Prepare synthetic PDF (with arithmetic error) + Excel ledger + invalid spoofed file
    pdf_bad_math = tmp_path / "evergreen_mismatch.pdf"
    create_digital_pdf(
        pdf_bad_math,
        {
            "invoice_number": "INV-2026-8801",
            "invoice_date": "2026-03-10",
            "supplier_name": "Evergreen Care Pharmacy",
            "customer_name": "Cottage Home Care Operations",
            "subtotal": "800.00",
            "tax": "64.00",
            "total": "964.00",  # Intentionally wrong (+100)
            "currency": "USD",
        },
    )
    xlsx_ledger = tmp_path / "ledger.xlsx"
    create_multisheet_xlsx(
        xlsx_ledger,
        [
            {
                "invoice_number": "INV-2026-8801",
                "invoice_date": "2026-03-10",
                "supplier_name": "Evergreen Care Pharmacy",
                "customer_name": "Cottage Home Care Operations",
                "subtotal": "800.00",
                "tax": "64.00",
                "total": "864.00",
                "currency": "USD",
            }
        ],
    )

    # 1. Batch upload with mixed valid + invalid files
    resp = client.post(
        "/api/v1/documents?sync=true",
        files=[
            ("files", (pdf_bad_math.name, pdf_bad_math.read_bytes(), "application/pdf")),
            ("files", (xlsx_ledger.name, xlsx_ledger.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("spoof.pdf", b"MZ\x90\x00notapdf", "application/pdf")),
        ],
    )
    assert resp.status_code == 202
    body = resp.json()
    assert len(body["accepted"]) == 2
    assert len(body["rejected"]) == 1
    assert body["rejected"][0]["error_code"] == "DISALLOWED_BINARY_SIGNATURE"

    pdf_doc_id = body["accepted"][0]["document_id"]
    pdf_job_id = body["accepted"][0]["job_id"]
    xlsx_doc_id = body["accepted"][1]["document_id"]

    # 2. Check job status & stage timings
    job_resp = client.get(f"/api/v1/jobs/{pdf_job_id}")
    assert job_resp.status_code == 200
    job_data = job_resp.json()
    assert job_data["status"] == "needs_review"
    assert "parsing" in job_data["stage_timings_ms"]

    # 3. Inspect extracted result & deterministic finding
    res_resp = client.get(f"/api/v1/documents/{pdf_doc_id}/result")
    assert res_resp.status_code == 200
    invoices = res_resp.json()["invoices"]
    assert len(invoices) == 1
    inv = invoices[0]
    assert inv["invoice_number"] == "INV-2026-8801"
    assert inv["total"] == "964.00"
    assert any(f["rule_id"] == "TOTAL_EQUALS_SUBTOTAL_PLUS_TAX" for f in inv["findings"])

    # 4. Verify safe file download headers
    dl_resp = client.get(f"/api/v1/documents/{pdf_doc_id}/file")
    assert dl_resp.status_code == 200
    assert dl_resp.headers.get("x-content-type-options") == "nosniff"

    # 5. Reconcile PDF against Excel BEFORE correction -> detects 100.00 mismatch
    recon_resp = client.post(
        "/api/v1/reconciliation-runs",
        json={
            "mode": "pdf_vs_spreadsheet",
            "left_document_ids": [pdf_doc_id],
            "right_document_ids": [xlsx_doc_id],
        },
    )
    assert recon_resp.status_code == 201
    recon = recon_resp.json()
    assert recon["summary"]["mismatched"] == 1

    # 6. Submit human correction fixing total -> re-validation clears arithmetic error and logs audit history
    corr_resp = client.post(
        f"/api/v1/invoices/{inv['id']}/corrections",
        json={
            "corrections": [
                {"field_name": "total", "corrected_value": "864.00", "reason": "Confirmed typo against ledger"}
            ],
            "actor": "qa-reviewer",
        },
    )
    assert corr_resp.status_code == 200
    corrected = corr_resp.json()
    assert corrected["total"] == "864.00"
    assert len(corrected["findings"]) == 0
    assert len(corrected["corrections"]) == 1
    assert corrected["corrections"][0]["original_value"] == "964.00"

    # 7. Approve invoice
    appr_resp = client.post(
        f"/api/v1/invoices/{inv['id']}/approve",
        json={"decision": "approved", "note": "Verified with Evergreen statement", "actor": "qa-reviewer"},
    )
    assert appr_resp.status_code == 200
    assert appr_resp.json()["review_status"] == "approved"

    # 8. Keyword & semantic search
    kw_resp = client.get("/api/v1/search?q=Evergreen&mode=keyword&currency=USD")
    assert kw_resp.status_code == 200
    assert kw_resp.json()["total"] >= 1

    sem_resp = client.get("/api/v1/search?q=pharmacy+home+care+operations&mode=semantic")
    assert sem_resp.status_code == 200
    assert sem_resp.json()["total"] >= 1
    assert sem_resp.json()["semantic_note"] is not None

    # 9. Reprocess idempotency (must NOT duplicate invoices!)
    reproc_resp = client.post(f"/api/v1/documents/{pdf_doc_id}/reprocess?sync=true")
    assert reproc_resp.status_code == 202
    after_reproc = client.get(f"/api/v1/documents/{pdf_doc_id}/result").json()
    assert len(after_reproc["invoices"]) == 1


def test_api_auth_enforcement(client: TestClient):
    settings = get_settings()
    settings.api_auth_token = "super-secret-test-token"
    try:
        # Health stays public
        assert client.get("/api/v1/health").status_code == 200
        # Protected endpoints require token
        assert client.get("/api/v1/documents").status_code == 401
        assert (
            client.get("/api/v1/documents", headers={"Authorization": "Bearer wrong-token"}).status_code == 401
        )
        assert (
            client.get("/api/v1/documents", headers={"Authorization": "Bearer super-secret-test-token"}).status_code
            == 200
        )
    finally:
        settings.api_auth_token = ""
