from __future__ import annotations

from ai.validation import FinancialValidator


def test_financial_validation_rules_and_central_required_fields():
    validator = FinancialValidator()
    valid_inv = {
        "invoice_number": "INV-100",
        "invoice_date": "2026-01-10",
        "supplier_name": "Acme Corp",
        "customer_name": "Care Guide",
        "currency": "USD",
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

    # A3: every missing central required field raises MISSING_FIELD
    empty_inv = {"confidence_score": 0.9}
    missing_errs, _, _ = validator.validate(empty_inv, [])
    missing_fields = {e["field_name"] for e in missing_errs if e["rule_code"] == "MISSING_FIELD"}
    assert missing_fields == set(FinancialValidator.REQUIRED_FIELDS)


def test_duplicate_detection_scoped_to_same_source():
    validator = FinancialValidator()
    inv = {
        "source_key": "hash_source_a",
        "invoice_number": "INV-200",
        "invoice_date": "2026-02-01",
        "supplier_name": "MedSupply",
        "customer_name": "Care Guide",
        "currency": "USD",
        "subtotal": 450.0,
        "tax": 50.0,
        "total": 500.0,
        "confidence_score": 0.9,
    }
    different_source = {**inv, "source_key": "hash_source_b"}
    same_source = {**inv, "source_key": "hash_source_a"}

    # Different file -> expected for cross-verification, NOT duplicate
    _, is_dup_diff, _ = validator.validate(inv, [different_source])
    assert is_dup_diff is False

    # Same file / sha256 -> duplicate
    errors, is_dup_same, needs_review = validator.validate(inv, [same_source])
    assert is_dup_same is True
    assert needs_review is True
    assert any(e["rule_code"] == "DUPLICATE_INVOICE" for e in errors)


def test_no_derived_subtotal_mismatch_when_line_items_incomplete():
    validator = FinancialValidator()
    inv = {
        "invoice_number": "INV-300",
        "invoice_date": "2026-02-05",
        "supplier_name": "Acme Corp",
        "customer_name": "Care Guide",
        "currency": "USD",
        "subtotal": 200.0,
        "tax": 20.0,
        "total": 220.0,
        "confidence_score": 0.9,
        "line_items": [
            {"description": "Gloves", "quantity": 2, "unit_price": 50.0, "amount": 100.0, "unparsed": False},
            {"description": "Corrupted row 12x ?", "quantity": None, "unit_price": None, "amount": None, "unparsed": True},
        ],
    }
    errors, _, needs_review = validator.validate(inv, [])
    codes = {e["rule_code"] for e in errors}
    assert "UNPARSED_LINE_ITEM" in codes
    assert "LINE_ITEMS_INCOMPLETE" in codes
    assert "SUBTOTAL_MISMATCH" not in codes
    assert needs_review is True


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
