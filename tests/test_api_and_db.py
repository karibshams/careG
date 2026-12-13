from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.database as database
from backend.main import app
from backend.models import Document
from backend.services import requeue_stuck_documents, search_documents
from tests.conftest import make_digital_pdf, make_xlsx


def _setup_test_client(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "api_test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local-hash")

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
    client, _ = _setup_test_client(tmp_path, monkeypatch)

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
                "Total: 130.00 USD"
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
        pdf_id = upload_resp.json()[0]["id"]

        detail = client.get(f"/api/documents/{pdf_id}").json()
        assert detail["status"] == "needs_review"
        invoice_id = detail["invoices"][0]["id"]

        patch_resp = client.patch(f"/api/invoices/{invoice_id}", json={"total": 110.0})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["manually_corrected"] is True
        assert patch_resp.json()["needs_review"] is False

        with open(xlsx_path, "rb") as f2:
            xlsx_resp = client.post(
                "/api/documents/upload",
                files=[("files", ("ledger.xlsx", f2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
            )
        assert xlsx_resp.status_code == 202
        xlsx_id = xlsx_resp.json()[0]["id"]

        kw = client.get("/api/documents/search", params={"q": "Acme Logistics", "mode": "keyword"}).json()
        assert kw["total"] >= 1
        sem = client.get("/api/documents/search", params={"q": "logistics invoice", "mode": "semantic"}).json()
        assert sem["total"] >= 1

        cv = client.post(
            "/api/cross-verify",
            json={"source_document_id": pdf_id, "target_document_id": xlsx_id, "mode": "pdf_vs_excel"},
        )
        assert cv.status_code == 200
        assert cv.json()["matched_count"] == 1

        # Corrupted PDF with valid %PDF- header fails extraction, then succeeds after reprocess
        bad_file = tmp_path / "corrupt.pdf"
        bad_file.write_bytes(b"%PDF-1.4\ncorrupted-body")
        with open(bad_file, "rb") as bf:
            bad_resp = client.post("/api/documents/upload", files=[("files", ("corrupt.pdf", bf, "application/pdf"))])
        assert bad_resp.status_code == 202
        bad_id = bad_resp.json()[0]["id"]
        assert client.get(f"/api/documents/{bad_id}/status").json()["status"] == "failed"

        make_digital_pdf(
            next((tmp_path / "uploads").glob("*corrupt.pdf")),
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


def test_pdf_vs_pdf_cross_verify_api(tmp_path: Path, monkeypatch):
    client, _ = _setup_test_client(tmp_path, monkeypatch)
    try:
        pdf_a = make_digital_pdf(
            tmp_path / "a.pdf",
            ["Invoice Number: INV-501\nInvoice Date: 2026-04-01\nSupplier: Alpha\nSubtotal: 100.00\nTax: 10.00\nTotal: 110.00 USD"],
        )
        pdf_b = make_digital_pdf(
            tmp_path / "b.pdf",
            ["Invoice Number: INV-501\nInvoice Date: 2026-04-01\nSupplier: Alpha\nSubtotal: 100.00\nTax: 10.00\nTotal: 125.00 USD"],
        )
        with open(pdf_a, "rb") as fa, open(pdf_b, "rb") as fb:
            id_a = client.post("/api/documents/upload", files=[("files", ("a.pdf", fa, "application/pdf"))]).json()[0]["id"]
            id_b = client.post("/api/documents/upload", files=[("files", ("b.pdf", fb, "application/pdf"))]).json()[0]["id"]

        res = client.post("/api/cross-verify", json={"source_document_id": id_a, "target_document_id": id_b, "mode": "pdf_vs_pdf"})
        assert res.status_code == 200
        body = res.json()
        assert body["mode"] == "pdf_vs_pdf"
        assert body["discrepancy_count"] == 1
        assert body["discrepancies"][0]["differences"][0]["field"] == "total"
    finally:
        app.dependency_overrides.clear()


def test_startup_requeue_stuck_documents(tmp_path: Path, monkeypatch):
    _, session_factory = _setup_test_client(tmp_path, monkeypatch)
    try:
        db = session_factory()
        stuck = Document(
            filename="stuck.pdf",
            file_type="pdf",
            file_size=123,
            file_hash="abc",
            storage_path=str(tmp_path / "missing.pdf"),
            status="processing",
        )
        db.add(stuck)
        db.commit()
        stuck_id = stuck.id
        db.close()

        requeued = requeue_stuck_documents(session_factory=session_factory, spawn_workers=False)
        assert stuck_id in requeued

        db = session_factory()
        refreshed = db.get(Document, stuck_id)
        assert refreshed.status == "pending"
        assert any(h.stage == "startup_recovery" for h in refreshed.processing_history)
        db.close()
    finally:
        app.dependency_overrides.clear()


def test_upload_security_magic_bytes_size_and_filename(tmp_path: Path, monkeypatch):
    client, _ = _setup_test_client(tmp_path, monkeypatch)
    try:
        # 1. Spoofed magic bytes (EXE header disguised as .pdf)
        spoofed = tmp_path / "evil.pdf"
        spoofed.write_bytes(b"MZ\x90\x00not-a-pdf")
        with open(spoofed, "rb") as f:
            resp = client.post("/api/documents/upload", files=[("files", ("../../evil.pdf", f, "application/pdf"))])
        assert resp.status_code == 400
        assert "signature" in resp.json()["detail"].lower()

        # 2. Oversized file limit
        monkeypatch.setenv("MAX_UPLOAD_MB", "1")
        big_csv = tmp_path / "big.csv"
        big_csv.write_bytes(b"a,b\n" * 300000)
        with open(big_csv, "rb") as f:
            resp2 = client.post("/api/documents/upload", files=[("files", ("big.csv", f, "text/csv"))])
        assert resp2.status_code == 400
        assert "limit" in resp2.json()["detail"].lower()

        # 3. Path traversal filename sanitized safely
        ok_pdf = make_digital_pdf(tmp_path / "ok.pdf", ["Invoice Number: INV-SEC-1\nTotal: 10.00"])
        with open(ok_pdf, "rb") as f:
            resp3 = client.post("/api/documents/upload", files=[("files", ("../../etc/passwd.pdf", f, "application/pdf"))])
        assert resp3.status_code == 202
        assert "/" not in resp3.json()[0]["filename"]
        assert "\\" not in resp3.json()[0]["filename"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(not os.getenv("DATABASE_URL", "").startswith("postgresql"), reason="PostgreSQL DATABASE_URL not set")
def test_postgres_pgvector_crud_and_search(tmp_path: Path):
    pg_url = os.environ["DATABASE_URL"]
    pg_engine = create_engine(pg_url, pool_pre_ping=True)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    database.init_db(pg_engine)

    db = PgSession()
    try:
        doc = Document(
            filename="pg_test.pdf",
            file_type="pdf",
            file_size=512,
            file_hash="pgtest123",
            storage_path=str(tmp_path / "pg_test.pdf"),
            status="completed",
            raw_text="Invoice Number: INV-PG-1 Supplier: Postgres Medical Total: 300.00",
            embedding=[0.05] * 384,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        kw = search_documents(db, q="Postgres Medical", mode="keyword")
        assert kw.total >= 1
        sem = search_documents(db, q="Postgres Medical", mode="semantic")
        assert sem.total >= 1
    finally:
        db.query(Document).filter(Document.file_hash == "pgtest123").delete()
        db.commit()
        db.close()
