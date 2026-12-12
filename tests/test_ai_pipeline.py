from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessingError, DocumentProcessor
from ai.providers import BaseLLMProvider, LLMConfig, get_llm_provider
from tests.conftest import (
    make_csv,
    make_digital_pdf,
    make_image,
    make_scanned_pdf,
    make_xlsx,
)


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


def test_scanned_pdf_ocr(tmp_path: Path):
    pdf = make_scanned_pdf(tmp_path / "scanned.pdf")
    with patch("ai.pipeline.pytesseract.image_to_string", return_value="Invoice Number: INV-SCAN-01\nTotal: 110.00"):
        doc = DocumentProcessor().extract(pdf)
    assert doc.ocr_used is True
    assert "INV-SCAN-01" in doc.raw_text


@pytest.mark.parametrize("ext,fmt", [("jpg", "JPEG"), ("png", "PNG"), ("tiff", "TIFF")])
def test_image_ocr_formats(tmp_path: Path, ext: str, fmt: str):
    img_path = make_image(tmp_path / f"receipt.{ext}", fmt)
    with patch("ai.pipeline.pytesseract.image_to_string", return_value="Invoice Number: INV-IMG-99\nTotal: 250.00"):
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


def test_xls_parsing(tmp_path: Path):
    xls_path = tmp_path / "legacy.xls"
    xls_path.write_bytes(b"mock-xls-binary")
    mock_sheets = {"Sheet1": pd.DataFrame([{"invoice_number": "INV-XLS-1", "total": 99.5}])}
    with patch("ai.pipeline.pd.read_excel", return_value=mock_sheets) as mocked:
        doc = DocumentProcessor().extract(xls_path)
    mocked.assert_called_once()
    assert doc.file_type == "xls"
    assert doc.structured_rows[0]["invoice_number"] == "INV-XLS-1"


@pytest.mark.parametrize("filename,content", [("bad.pdf", b"not-a-pdf"), ("bad.png", b"not-an-image"), ("bad.xlsx", b"not-zip"), ("empty.pdf", b"")])
def test_corrupted_and_empty_files(tmp_path: Path, filename: str, content: bytes):
    path = tmp_path / filename
    path.write_bytes(content)
    with pytest.raises(DocumentProcessingError):
        DocumentProcessor().extract(path)


def test_invoice_extraction_and_missing_fields(tmp_path: Path):
    processor = DocumentProcessor()
    extractor = InvoiceExtractor()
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
