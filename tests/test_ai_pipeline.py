from __future__ import annotations

import os
import shutil
import time
import tracemalloc
from pathlib import Path

import pytest
from dotenv import load_dotenv

from ai.embeddings import EmbeddingService
from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessingError, DocumentProcessor
from ai.providers import BaseLLMProvider, LLMConfig, get_llm_provider
from tests.conftest import (
    make_csv,
    make_digital_pdf,
    make_image,
    make_scanned_pdf,
    make_xls,
    make_xlsx,
)

load_dotenv()

HAS_TESSERACT = bool(shutil.which("tesseract") or os.getenv("TESSERACT_CMD", "").strip())
HAS_GROQ_KEY = bool(os.getenv("LLM_API_KEY", "").strip())

INVOICE_TEXT_P1 = """Invoice Number: INV-2026-101
Invoice Date: 2026-01-15
Supplier: Acme Medical Supplies
Customer: Care Guide Clinic
Surgical Gloves 2 50.00 100.00
Face Masks 5 20.00 100.00
Subtotal: 200.00
Tax: 20.00
Total: 220.00 USD"""


def test_digital_pdf_and_multipage_extraction(tmp_path: Path):
    pdf = make_digital_pdf(tmp_path / "multi.pdf", [INVOICE_TEXT_P1, "Page 2: Payment terms Net 30."])
    doc = DocumentProcessor().extract(pdf)
    assert doc.file_type == "pdf"
    assert doc.page_count == 2
    assert doc.ocr_used is False
    assert "INV-2026-101" in doc.raw_text
    assert "Net 30" in doc.raw_text


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract binary not installed locally")
def test_real_scanned_pdf_ocr(tmp_path: Path):
    pdf = make_scanned_pdf(tmp_path / "scanned.pdf", "Invoice Number: INV-SCAN-01\nTotal: 110.00")
    doc = DocumentProcessor().extract(pdf)
    assert doc.ocr_used is True
    assert "INV-SCAN-01" in doc.raw_text


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract binary not installed locally")
@pytest.mark.parametrize("ext,fmt", [("jpg", "JPEG"), ("png", "PNG"), ("tiff", "TIFF")])
def test_real_image_ocr_formats(tmp_path: Path, ext: str, fmt: str):
    img_path = make_image(tmp_path / f"receipt.{ext}", fmt, "Invoice Number: INV-IMG-99\nTotal: 250.00")
    doc = DocumentProcessor().extract(img_path)
    assert doc.ocr_used is True
    assert doc.file_type == ext
    assert "INV-IMG-99" in doc.raw_text


def test_xlsx_multisheet_and_csv_parsing(tmp_path: Path):
    xlsx_path = make_xlsx(
        tmp_path / "invoices.xlsx",
        {
            "January": [
                {
                    "invoice_number": "INV-10",
                    "invoice_date": "2026-01-10",
                    "supplier_name": "MedTech",
                    "customer_name": "CareG",
                    "subtotal": 100.0,
                    "tax": 10.0,
                    "total": 110.0,
                    "currency": "USD",
                }
            ],
            "February": [
                {
                    "invoice_number": "INV-11",
                    "invoice_date": "2026-02-10",
                    "supplier_name": "BioLab",
                    "customer_name": "CareG",
                    "subtotal": 200.0,
                    "tax": 20.0,
                    "total": 220.0,
                    "currency": "USD",
                }
            ],
        },
    )
    processor = DocumentProcessor()
    doc = processor.extract(xlsx_path)
    assert doc.sheet_names == ["January", "February"]
    assert doc.page_count == 2
    assert len(doc.structured_rows) == 2

    csv_path = make_csv(
        tmp_path / "invoices.csv",
        [{"invoice_number": "INV-CSV-1", "supplier_name": "PharmaCo", "total": 55.0}],
    )
    csv_doc = processor.extract(csv_path)
    assert csv_doc.file_type == "csv"
    assert len(csv_doc.structured_rows) == 1


def test_real_xls_parsing(tmp_path: Path):
    xls_path = make_xls(
        tmp_path / "legacy.xls",
        {
            "Sheet1": [{"invoice_number": "INV-XLS-1", "supplier_name": "LegacyCorp", "total": 99.5}],
            "Sheet2": [{"invoice_number": "INV-XLS-2", "supplier_name": "LegacyCorp", "total": 45.0}],
        },
    )
    doc = DocumentProcessor().extract(xls_path)
    assert doc.file_type == "xls"
    assert doc.sheet_names == ["Sheet1", "Sheet2"]
    assert len(doc.structured_rows) == 2
    assert doc.structured_rows[0]["invoice_number"] == "INV-XLS-1"


@pytest.mark.parametrize(
    "filename,content",
    [("bad.pdf", b"not-a-pdf"), ("bad.png", b"not-an-image"), ("bad.xlsx", b"not-zip"), ("empty.pdf", b"")],
)
def test_corrupted_and_empty_files(tmp_path: Path, filename: str, content: bytes):
    path = tmp_path / filename
    path.write_bytes(content)
    with pytest.raises(DocumentProcessingError):
        DocumentProcessor().extract(path)


def test_invoice_extraction_and_missing_fields(tmp_path: Path):
    processor = DocumentProcessor()
    extractor = InvoiceExtractor(provider=None)
    extractor.provider = None  # force deterministic path for unit test
    pdf = make_digital_pdf(tmp_path / "inv.pdf", [INVOICE_TEXT_P1])
    doc = processor.extract(pdf)
    invoices = extractor.extract(doc)
    assert len(invoices) == 1
    inv = invoices[0]
    assert inv["invoice_number"] == "INV-2026-101"
    assert inv["invoice_date"] == "2026-01-15"
    assert inv["supplier_name"] == "Acme Medical Supplies"
    assert inv["customer_name"] == "Care Guide Clinic"
    assert inv["subtotal"] == 200.0
    assert inv["tax"] == 20.0
    assert inv["total"] == 220.0
    assert inv["currency"] == "USD"
    assert len(inv["line_items"]) == 2

    partial_pdf = make_digital_pdf(tmp_path / "partial.pdf", ["Invoice Number: INV-PARTIAL\nTotal: 50.00"])
    partial_doc = processor.extract(partial_pdf)
    partial_inv = extractor.extract(partial_doc)[0]
    assert partial_inv["invoice_number"] == "INV-PARTIAL"
    assert partial_inv["supplier_name"] is None
    assert partial_inv["tax"] is None


def test_provider_switching_interface():
    assert get_llm_provider(LLMConfig("groq", "llama-3.1-8b-instant", "", "https://api.groq.com/openai/v1")) is None
    groq_p = get_llm_provider(LLMConfig("groq", "llama-3.1-8b-instant", "key", "https://api.groq.com/openai/v1"))
    openai_p = get_llm_provider(LLMConfig("openai", "gpt-4o-mini", "key", "https://api.openai.com/v1"))
    claude_p = get_llm_provider(LLMConfig("anthropic", "claude-3-5-haiku-latest", "key", "https://api.anthropic.com/v1"))
    assert isinstance(groq_p, BaseLLMProvider)
    assert isinstance(openai_p, BaseLLMProvider)
    assert isinstance(claude_p, BaseLLMProvider)


def test_default_sentence_embedding_and_hash_fallback():
    default_svc = EmbeddingService(provider="fastembed")
    v1 = default_svc.generate("Medical invoice for surgical supplies")
    v2 = default_svc.generate("Hospital bill for clinical equipment")
    v3 = default_svc.generate("Python asyncio event loop tutorial")
    assert len(v1) == 384
    assert EmbeddingService.cosine_similarity(v1, v2) > EmbeddingService.cosine_similarity(v1, v3)

    hash_svc = EmbeddingService(provider="local-hash")
    vh = hash_svc.generate("Invoice INV-101")
    assert len(vh) == 384


def test_thousand_page_pdf_performance(tmp_path: Path):
    pages = [
        f"Invoice Page {i + 1}\nInvoice Number: INV-{1000 + i}\nSupplier: Bulk Medical\nTotal: 100.00 USD"
        for i in range(1000)
    ]
    pdf_path = make_digital_pdf(tmp_path / "large_1000.pdf", pages)

    tracemalloc.start()
    t0 = time.perf_counter()
    doc = DocumentProcessor().extract(pdf_path)
    elapsed_s = time.perf_counter() - t0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    peak_mb = peak_bytes / (1024 * 1024)
    print(f"\n[1000-page PDF] elapsed={elapsed_s:.3f}s peak_memory={peak_mb:.2f}MB")
    assert doc.page_count == 1000
    assert "INV-1999" in doc.raw_text


@pytest.mark.skipif(not HAS_GROQ_KEY, reason="LLM_API_KEY not set in environment")
def test_live_groq_llm_extraction(tmp_path: Path):
    pdf = make_digital_pdf(tmp_path / "groq_inv.pdf", [INVOICE_TEXT_P1])
    doc = DocumentProcessor().extract(pdf)
    provider = get_llm_provider()
    assert provider is not None
    invoices = InvoiceExtractor(provider=provider).extract(doc)
    assert len(invoices) == 1
    assert invoices[0]["invoice_number"] == "INV-2026-101"
    assert invoices[0]["total"] == 220.0
