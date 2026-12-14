from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessor
from ai.validation import FinancialValidator

DUMMY_DIR = Path(__file__).parent / "fixtures" / "dummy"
HAS_TESSERACT = bool(shutil.which("tesseract") or os.getenv("TESSERACT_CMD", "").strip())


def _det_extractor() -> InvoiceExtractor:
    ext = InvoiceExtractor(provider=None)
    ext.provider = None
    return ext


def test_dummy_csv_header_fields_and_intra_file_duplicate():
    expected = json.loads((DUMMY_DIR / "invoices.csv.expected.json").read_text(encoding="utf-8"))
    doc = DocumentProcessor().extract(DUMMY_DIR / "invoices.csv")
    invoices = _det_extractor().extract(doc)
    assert len(invoices) == 3

    validator = FinancialValidator()
    existing = []
    dup_numbers = []
    for inv in invoices:
        inv["source_key"] = "invoices.csv"
        errors, is_dup, _ = validator.validate(inv, existing)
        if is_dup:
            dup_numbers.append(inv["invoice_number"])
        existing.append(inv)

    assert dup_numbers == expected["duplicate_invoice_numbers"]
    for idx, exp_inv in enumerate(expected["invoices"]):
        for k, v in exp_inv.items():
            assert invoices[idx][k] == v


def test_dummy_ledger_xlsx_skips_summary_sheet_and_no_cross_file_duplicate():
    expected = json.loads((DUMMY_DIR / "ledger.xlsx.expected.json").read_text(encoding="utf-8"))
    doc = DocumentProcessor().extract(DUMMY_DIR / "ledger.xlsx")
    assert doc.sheet_names == expected["sheet_names"]
    assert doc.skipped_sheets == expected["skipped_sheets"]

    invoices = _det_extractor().extract(doc)
    assert len(invoices) == len(expected["invoices"])
    for got, exp in zip(invoices, expected["invoices"]):
        for k, v in exp.items():
            assert got[k] == v

    # INV-1001 in ledger.xlsx must NOT be flagged as duplicate of INV-1001 in invoices.csv
    csv_doc = DocumentProcessor().extract(DUMMY_DIR / "invoices.csv")
    csv_invs = _det_extractor().extract(csv_doc)
    for ci in csv_invs:
        ci["source_key"] = "invoices.csv"
    invoices[0]["source_key"] = "ledger.xlsx"
    _, is_dup, _ = FinancialValidator().validate(invoices[0], csv_invs)
    assert is_dup is False


def test_dummy_digital_pdf_and_math_error_pdf_with_line_items():
    proc = DocumentProcessor()
    ext = _det_extractor()
    val = FinancialValidator()

    exp_a = json.loads((DUMMY_DIR / "invoice_A_digital.pdf.expected.json").read_text(encoding="utf-8"))
    doc_a = proc.extract(DUMMY_DIR / "invoice_A_digital.pdf")
    inv_a = ext.extract(doc_a)[0]
    assert len(inv_a["line_items"]) == exp_a["line_item_count"]
    for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "total"):
        assert inv_a[k] == exp_a[k]
    errs_a, _, needs_rev_a = val.validate(inv_a, [])
    assert errs_a == []
    assert needs_rev_a is False

    exp_c = json.loads((DUMMY_DIR / "invoice_C_wrong_total.pdf.expected.json").read_text(encoding="utf-8"))
    doc_c = proc.extract(DUMMY_DIR / "invoice_C_wrong_total.pdf")
    inv_c = ext.extract(doc_c)[0]
    assert len(inv_c["line_items"]) == exp_c["line_item_count"]
    for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "total"):
        assert inv_c[k] == exp_c[k]
    errs_c, _, needs_rev_c = val.validate(inv_c, [])
    codes_c = {e["rule_code"] for e in errs_c}
    for code in exp_c["expected_error_codes"]:
        assert code in codes_c
    assert needs_rev_c is True


def test_dummy_cross_verify_pdf_vs_pdf_and_pdf_vs_excel():
    proc = DocumentProcessor()
    ext = _det_extractor()
    val = FinancialValidator()

    inv_a = ext.extract(proc.extract(DUMMY_DIR / "invoice_A_digital.pdf"))
    inv_c = ext.extract(proc.extract(DUMMY_DIR / "invoice_C_wrong_total.pdf"))
    ledger = ext.extract(proc.extract(DUMMY_DIR / "ledger.xlsx"))

    p2p = val.compare_invoices(inv_a, inv_c, mode="pdf_vs_pdf")
    assert p2p["matched_count"] == 0
    assert p2p["missing_in_target_count"] == 1
    assert p2p["missing_in_source_count"] == 1

    p2e = val.compare_invoices(inv_a, ledger, mode="pdf_vs_excel")
    assert p2e["discrepancy_count"] == 1
    assert p2e["discrepancies"][0]["invoice_number"] == "INV-1001"
    assert p2e["discrepancies"][0]["differences"][0]["field"] == "total"
    assert p2e["missing_in_source_count"] == 1


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract binary not installed in agent shell PATH")
def test_dummy_scanned_pdf_ocr():
    exp = json.loads((DUMMY_DIR / "invoice_A_scanned.pdf.expected.json").read_text(encoding="utf-8"))
    doc = DocumentProcessor().extract(DUMMY_DIR / "invoice_A_scanned.pdf")
    assert doc.ocr_used is True
    inv = _det_extractor().extract(doc)[0]
    assert len(inv["line_items"]) == exp["line_item_count"]
    for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "total"):
        assert inv[k] == exp[k]


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract binary not installed in agent shell PATH")
def test_dummy_photo_png_ocr_and_missing_customer():
    exp = json.loads((DUMMY_DIR / "invoice_B_photo.png.expected.json").read_text(encoding="utf-8"))
    doc = DocumentProcessor().extract(DUMMY_DIR / "invoice_B_photo.png")
    assert doc.ocr_used is True
    inv = _det_extractor().extract(doc)[0]
    assert inv["invoice_date"] == exp["invoice_date"]
    assert inv["customer_name"] is None
    assert len(inv["line_items"]) == exp["line_item_count"]
    errs, _, needs_rev = FinancialValidator().validate(inv, [])
    assert needs_rev is True
    assert any(
        e["rule_code"] == "MISSING_FIELD" and e["field_name"] == exp["expected_missing_field"]
        for e in errs
    )
