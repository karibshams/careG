from __future__ import annotations

import math
from typing import Any


class FinancialValidator:
    """Validates extracted invoice fields, arithmetic consistency, duplicates, and cross-document matches."""

    REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
    COMPARE_FIELDS = ("supplier_name", "invoice_date", "subtotal", "tax", "total", "currency")

    @staticmethod
    def _norm_str(val: str | None) -> str:
        return (val or "").strip().lower()

    @staticmethod
    def _is_valid_number(val: Any) -> bool:
        if val is None:
            return True
        try:
            num = float(val)
            return math.isfinite(num) and num >= 0.0
        except (TypeError, ValueError):
            return False

    def validate(
        self,
        invoice: dict[str, Any],
        existing_invoices: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], bool, bool]:
        """Return (errors, is_duplicate, needs_review) for a single invoice payload."""
        errors: list[dict[str, Any]] = []
        is_duplicate = False

        for field in self.REQUIRED_FIELDS:
            if invoice.get(field) in (None, ""):
                errors.append(
                    {
                        "rule_code": "MISSING_FIELD",
                        "severity": "error",
                        "field_name": field,
                        "message": f"Required field '{field}' is missing.",
                    }
                )

        for num_field in ("subtotal", "tax", "total"):
            val = invoice.get(num_field)
            if not self._is_valid_number(val):
                errors.append(
                    {
                        "rule_code": "INVALID_NUMERIC",
                        "severity": "error",
                        "field_name": num_field,
                        "message": f"Field '{num_field}' has invalid or negative numeric value: {val}.",
                    }
                )

        line_items = invoice.get("line_items") or []
        line_sum = 0.0
        has_line_amounts = False

        for idx, item in enumerate(line_items):
            qty, unit_price, amount = item.get("quantity"), item.get("unit_price"), item.get("amount")
            for fname, fval in (("quantity", qty), ("unit_price", unit_price), ("amount", amount)):
                if not self._is_valid_number(fval):
                    errors.append(
                        {
                            "rule_code": "INVALID_NUMERIC",
                            "severity": "error",
                            "field_name": f"line_items[{idx}].{fname}",
                            "message": f"Line item {idx + 1} has invalid {fname}: {fval}.",
                        }
                    )

            if qty is not None and unit_price is not None and amount is not None:
                expected = round(float(qty) * float(unit_price), 2)
                if abs(expected - float(amount)) > 0.02:
                    errors.append(
                        {
                            "rule_code": "LINE_ITEM_MISMATCH",
                            "severity": "error",
                            "field_name": f"line_items[{idx}].amount",
                            "message": f"Line item '{item.get('description')}' amount {amount} != {qty} x {unit_price} ({expected}).",
                        }
                    )
            if amount is not None and self._is_valid_number(amount):
                line_sum += float(amount)
                has_line_amounts = True

        subtotal, tax, total = invoice.get("subtotal"), invoice.get("tax"), invoice.get("total")

        if has_line_amounts and subtotal is not None and self._is_valid_number(subtotal):
            if abs(round(line_sum, 2) - float(subtotal)) > 0.05:
                errors.append(
                    {
                        "rule_code": "SUBTOTAL_MISMATCH",
                        "severity": "error",
                        "field_name": "subtotal",
                        "message": f"Subtotal {subtotal} does not match sum of line items ({round(line_sum, 2)}).",
                    }
                )

        if subtotal is not None and total is not None and self._is_valid_number(subtotal) and self._is_valid_number(total):
            tax_val = float(tax) if tax is not None and self._is_valid_number(tax) else 0.0
            expected_total = round(float(subtotal) + tax_val, 2)
            if abs(expected_total - float(total)) > 0.05:
                errors.append(
                    {
                        "rule_code": "TOTAL_MISMATCH",
                        "severity": "error",
                        "field_name": "total",
                        "message": f"Total {total} does not match subtotal + tax ({expected_total}).",
                    }
                )

        conf = invoice.get("confidence_score")
        if conf is not None and float(conf) < 0.7:
            errors.append(
                {
                    "rule_code": "LOW_CONFIDENCE",
                    "severity": "warning",
                    "field_name": "confidence_score",
                    "message": f"Low extraction confidence ({conf}); manual review recommended.",
                }
            )

        if existing_invoices and invoice.get("invoice_number"):
            inv_num = self._norm_str(invoice.get("invoice_number"))
            supplier = self._norm_str(invoice.get("supplier_name"))
            inv_total = invoice.get("total")
            inv_date = self._norm_str(invoice.get("invoice_date"))

            for existing in existing_invoices:
                if self._norm_str(existing.get("invoice_number")) != inv_num:
                    continue
                same_supplier = supplier and self._norm_str(existing.get("supplier_name")) == supplier
                same_total = (
                    inv_total is not None
                    and existing.get("total") is not None
                    and abs(float(inv_total) - float(existing["total"])) <= 0.01
                )
                same_date = inv_date and self._norm_str(existing.get("invoice_date")) == inv_date
                if same_supplier and (same_total or same_date):
                    is_duplicate = True
                    errors.append(
                        {
                            "rule_code": "DUPLICATE_INVOICE",
                            "severity": "warning",
                            "field_name": "invoice_number",
                            "message": f"Duplicate invoice detected for {invoice.get('invoice_number')} ({invoice.get('supplier_name')}).",
                        }
                    )
                    break

        return errors, is_duplicate, len(errors) > 0

    def compare_invoices(
        self,
        source_records: list[dict[str, Any]],
        target_records: list[dict[str, Any]],
        mode: str = "pdf_vs_pdf",
    ) -> dict[str, Any]:
        """Cross-verify invoices between two documents (PDF vs PDF or PDF vs Excel)."""
        def _key(rec: dict[str, Any]) -> str:
            num = self._norm_str(rec.get("invoice_number"))
            if num:
                return f"num:{num}"
            return f"meta:{self._norm_str(rec.get('supplier_name'))}|{self._norm_str(rec.get('invoice_date'))}|{rec.get('total')}"

        target_map = {_key(r): r for r in target_records}
        source_map = {_key(r): r for r in source_records}

        matched, discrepancies, missing_in_target, missing_in_source = [], [], [], []

        for k, src in source_map.items():
            tgt = target_map.get(k)
            if tgt is None:
                missing_in_target.append({"invoice_number": src.get("invoice_number"), "source": src})
                continue

            diffs = []
            for field in self.COMPARE_FIELDS:
                s_val, t_val = src.get(field), tgt.get(field)
                if field in ("subtotal", "tax", "total"):
                    if s_val is not None and t_val is not None and abs(float(s_val) - float(t_val)) > 0.02:
                        diffs.append({"field": field, "source": s_val, "target": t_val})
                    elif (s_val is None) != (t_val is None):
                        diffs.append({"field": field, "source": s_val, "target": t_val})
                else:
                    if self._norm_str(str(s_val) if s_val is not None else "") != self._norm_str(
                        str(t_val) if t_val is not None else ""
                    ):
                        diffs.append({"field": field, "source": s_val, "target": t_val})

            if diffs:
                discrepancies.append({"invoice_number": src.get("invoice_number"), "differences": diffs})
            else:
                matched.append({"invoice_number": src.get("invoice_number"), "total": src.get("total")})

        for k, tgt in target_map.items():
            if k not in source_map:
                missing_in_source.append({"invoice_number": tgt.get("invoice_number"), "target": tgt})

        return {
            "mode": mode,
            "source_count": len(source_records),
            "target_count": len(target_records),
            "matched_count": len(matched),
            "discrepancy_count": len(discrepancies),
            "missing_in_target_count": len(missing_in_target),
            "missing_in_source_count": len(missing_in_source),
            "matched": matched,
            "discrepancies": discrepancies,
            "missing_in_target": missing_in_target,
            "missing_in_source": missing_in_source,
        }
