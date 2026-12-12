from __future__ import annotations

from ai.validation import FinancialValidator


def test_financial_validation_rules():
    validator = FinancialValidator()
    valid_inv = {
        "invoice_number": "INV-100",
        "invoice_date": "2026-01-10",
        "supplier_name": "Acme Corp",
        "subtotal": 100.0,
        "tax": 10.0,
        "total": 110.0,
        "confidence_score": 0.92,
        "line_items": [{"description": "Item A", "quantity": 2, "unit_price": 50.0, "amount": 100.0}],
    }
    errors, is_dup, needs_review = validator.validate(valid_inv, [])
    assert errors == []
    assert is_dup is False
    assert needs_review is False

    bad_inv = {
        "invoice_number": None,
        "invoice_date": "2026-01-10",
        "supplier_name": "Acme Corp",
        "subtotal": 100.0,
        "tax": 10.0,
        "total": 150.0,
        "confidence_score": 0.5,
        "line_items": [{"description": "Item A", "quantity": 2, "unit_price": 40.0, "amount": 90.0}],
    }
    errors, _, needs_review = validator.validate(bad_inv, [])
    codes = {e["rule_code"] for e in errors}
    assert "MISSING_FIELD" in codes
    assert "LINE_ITEM_MISMATCH" in codes
    assert "SUBTOTAL_MISMATCH" in codes
    assert "TOTAL_MISMATCH" in codes
    assert "LOW_CONFIDENCE" in codes
    assert needs_review is True


def test_duplicate_detection_avoids_false_positives():
    validator = FinancialValidator()
    inv = {
        "invoice_number": "INV-200",
        "invoice_date": "2026-02-01",
        "supplier_name": "MedSupply",
        "total": 500.0,
        "confidence_score": 0.9,
    }
    same_doc = dict(inv)
    different_supplier = {**inv, "supplier_name": "OtherVendor"}

    _, is_dup_diff, _ = validator.validate(inv, [different_supplier])
    assert is_dup_diff is False

    errors, is_dup_same, needs_review = validator.validate(inv, [same_doc])
    assert is_dup_same is True
    assert needs_review is True
    assert any(e["rule_code"] == "DUPLICATE_INVOICE" for e in errors)


def test_pdf_vs_pdf_and_pdf_vs_excel_comparison():
    validator = FinancialValidator()
    src = [
        {"invoice_number": "INV-1", "supplier_name": "Acme", "invoice_date": "2026-01-01", "subtotal": 100.0, "tax": 10.0, "total": 110.0, "currency": "USD"},
        {"invoice_number": "INV-2", "supplier_name": "Beta", "invoice_date": "2026-01-02", "subtotal": 200.0, "tax": 20.0, "total": 220.0, "currency": "USD"},
    ]
    tgt = [
        {"invoice_number": "INV-1", "supplier_name": "Acme", "invoice_date": "2026-01-01", "subtotal": 100.0, "tax": 10.0, "total": 110.0, "currency": "USD"},
        {"invoice_number": "INV-2", "supplier_name": "Beta", "invoice_date": "2026-01-02", "subtotal": 200.0, "tax": 20.0, "total": 250.0, "currency": "USD"},
        {"invoice_number": "INV-3", "supplier_name": "Gamma", "invoice_date": "2026-01-03", "subtotal": 50.0, "tax": 5.0, "total": 55.0, "currency": "USD"},
    ]
    res = validator.compare_invoices(src, tgt, mode="pdf_vs_excel")
    assert res["mode"] == "pdf_vs_excel"
    assert res["matched_count"] == 1
    assert res["discrepancy_count"] == 1
    assert res["missing_in_source_count"] == 1
    assert res["discrepancies"][0]["differences"][0]["field"] == "total"
