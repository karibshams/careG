from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.database as database
from backend.main import app
from backend.services import process_document_job
from tests.conftest import make_digital_pdf, make_xlsx


def _setup_test_client(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "api_test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("LLM_API_KEY", "")

    test_engine = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr("backend.services.SessionLocal", TestingSessionLocal)

    database.init_db(test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[database.get_db] = override_get_db
    return TestClient(app), TestingSessionLocal


def test_full_api_workflow_search_correction_reprocess_and_cross_verify(tmp_path: Path, monkeypatch):
    client, session_factory = _setup_test_client(tmp_path, monkeypatch)

    try:
        assert client.get("/api/health").json() == {"status": "ok"}

        pdf_path = make_digital_pdf(
            tmp_path / "acme_invoice.pdf",
            [
                "Invoice Number: INV-9001\n"
                "Invoice Date: 2026-03-01\n"
                "Supplier: Acme Logistics\n"
                "Customer: Care Guide\n"
                "Subtotal: 100.00\n"
                "Tax: 10.00\n"
                "Total: 130.00 USD"  # intentional mismatch -> needs_review
            ],
        )
        xlsx_path = make_xlsx(
            tmp_path / "ledger.xlsx",
            {
                "Ledger": [
                    {
                        "invoice_number": "INV-9001",
                        "invoice_date": "2026-03-01",
                        "supplier_name": "Acme Logistics",
                        "customer_name": "Care Guide",
                        "subtotal": 100.0,
                        "tax": 10.0,
                        "total": 110.0,
                        "currency": "USD",
                    }
                ]
            },
        )

        with open(pdf_path, "rb") as f1:
            upload_resp = client.post(
                "/api/documents/upload",
                files=[("files", ("acme_invoice.pdf", f1, "application/pdf"))],
            )
        assert upload_resp.status_code == 202
        docs = upload_resp.json()
        assert len(docs) == 1
        pdf_id = docs[0]["id"]

        # TestClient runs BackgroundTasks synchronously; verify status & detail
        detail_resp = client.get(f"/api/documents/{pdf_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["status"] == "needs_review"
        assert len(detail["validation_errors"]) >= 1
        assert len(detail["processing_history"]) >= 1
        invoice_id = detail["invoices"][0]["id"]

        # Manual correction fixes total -> 110.00
        patch_resp = client.patch(f"/api/invoices/{invoice_id}", json={"total": 110.0})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["manually_corrected"] is True
        assert patch_resp.json()["needs_review"] is False

        # Upload Excel ledger for PDF-vs-Excel cross-verification
        with open(xlsx_path, "rb") as f2:
            xlsx_resp = client.post(
                "/api/documents/upload",
                files=[("files", ("ledger.xlsx", f2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
            )
        assert xlsx_resp.status_code == 202
        xlsx_id = xlsx_resp.json()[0]["id"]

        # Keyword & semantic search
        kw = client.get("/api/documents/search", params={"q": "Acme Logistics", "mode": "keyword"}).json()
        assert kw["total"] >= 1
        sem = client.get("/api/documents/search", params={"q": "logistics invoice", "mode": "semantic"}).json()
        assert sem["total"] >= 1

        # Cross-verify PDF vs Excel
        cv = client.post(
            "/api/cross-verify",
            json={"source_document_id": pdf_id, "target_document_id": xlsx_id, "mode": "pdf_vs_excel"},
        )
        assert cv.status_code == 200
        assert cv.json()["matched_count"] == 1

        # Failed-job reprocessing test
        bad_file = tmp_path / "corrupt.pdf"
        bad_file.write_bytes(b"corrupt")
        with open(bad_file, "rb") as bf:
            bad_resp = client.post("/api/documents/upload", files=[("files", ("corrupt.pdf", bf, "application/pdf"))])
        bad_id = bad_resp.json()[0]["id"]
        assert client.get(f"/api/documents/{bad_id}/status").json()["status"] == "failed"

        # Replace corrupt file on disk and trigger reprocess
        make_digital_pdf(
            Path(tmp_path / "uploads").glob("*corrupt.pdf").__next__(),
            [
                "Invoice Number: INV-FIXED\n"
                "Invoice Date: 2026-03-05\n"
                "Supplier: FixedCo\n"
                "Customer: Care Guide\n"
                "Subtotal: 50.00\n"
                "Tax: 0.00\n"
                "Total: 50.00 USD"
            ],
        )
        reproc = client.post(f"/api/documents/{bad_id}/reprocess")
        assert reproc.status_code == 202
        assert client.get(f"/api/documents/{bad_id}/status").json()["status"] == "completed"

        dash = client.get("/api/dashboard").json()
        assert dash["total_documents"] == 3
    finally:
        app.dependency_overrides.clear()
