from __future__ import annotations

import re
from typing import Any

from ai.pipeline import ExtractedDocument
from ai.providers import BaseLLMProvider, get_llm_provider

EXTRACTION_SYSTEM_PROMPT = """You are an invoice information extraction engine.
Extract the following fields from the document text and return ONLY valid JSON:
{
  "invoice_number": string | null,
  "invoice_date": string | null,
  "supplier_name": string | null,
  "customer_name": string | null,
  "subtotal": number | null,
  "tax": number | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {"description": string, "quantity": number | null, "unit_price": number | null, "amount": number | null}
  ],
  "confidence_score": number
}
Rules:
- Never invent or guess missing values; use null when unavailable.
- Normalize dates to YYYY-MM-DD when unambiguous.
- confidence_score must be between 0.0 and 1.0."""


class InvoiceExtractor:
    """Structured invoice extractor supporting LLM providers, spreadsheets, and rule-based fallback."""

    CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT", "₹": "INR"}

    def __init__(self, provider: BaseLLMProvider | None = None) -> None:
        self.provider = provider if provider is not None else get_llm_provider()

    @staticmethod
    def to_float(value: Any) -> float | None:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return round(float(value), 2)
        cleaned = re.sub(r"[,$\€\£\৳\₹\s]", "", str(value))
        try:
            return round(float(cleaned), 2)
        except ValueError:
            return None

    @staticmethod
    def match_first(text: str, patterns: list[str]) -> str | None:
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                val = match.group(1).strip()
                if val:
                    return val
        return None

    def extract_currency(self, text: str) -> str | None:
        code_match = re.search(r"\b(USD|EUR|GBP|BDT|INR|CAD|AUD)\b", text, re.IGNORECASE)
        if code_match:
            return code_match.group(1).upper()
        for sym, code in self.CURRENCY_SYMBOLS.items():
            if sym in text:
                return code
        return None

    def extract_line_items(self, text: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        pattern = re.compile(
            r"^(?P<desc>[A-Za-z0-9][A-Za-z0-9\s\-_/,.()]{2,50}?)\s+"
            r"(?P<qty>\d+(?:\.\d+)?)\s+"
            r"[\$€£]?(?P<price>\d+(?:,\d{3})*(?:\.\d{1,2})?)\s+"
            r"[\$€£]?(?P<amount>\d+(?:,\d{3})*(?:\.\d{1,2})?)$",
            re.MULTILINE,
        )
        for m in pattern.finditer(text):
            desc = m.group("desc").strip()
            if any(k in desc.lower() for k in ("subtotal", "total", "tax", "invoice", "date")):
                continue
            items.append(
                {
                    "description": desc,
                    "quantity": self.to_float(m.group("qty")),
                    "unit_price": self.to_float(m.group("price")),
                    "amount": self.to_float(m.group("amount")),
                }
            )
        return items

    def extract_from_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert structured spreadsheet rows into normalized invoice records."""
        if not rows:
            return []

        grouped: dict[str, dict[str, Any]] = {}
        for idx, row in enumerate(rows):
            lower = {str(k).lower().strip(): v for k, v in row.items()}
            inv_num = (
                lower.get("invoice_number")
                or lower.get("invoice no")
                or lower.get("invoice #")
                or lower.get("invoice")
            )
            key = str(inv_num).strip() if inv_num is not None else f"ROW-{idx + 1}"

            if key not in grouped:
                grouped[key] = {
                    "invoice_number": str(inv_num).strip() if inv_num is not None else None,
                    "invoice_date": str(lower.get("invoice_date") or lower.get("date") or "").strip() or None,
                    "supplier_name": str(
                        lower.get("supplier_name") or lower.get("supplier") or lower.get("vendor") or ""
                    ).strip()
                    or None,
                    "customer_name": str(
                        lower.get("customer_name") or lower.get("customer") or lower.get("client") or ""
                    ).strip()
                    or None,
                    "subtotal": self.to_float(lower.get("subtotal")),
                    "tax": self.to_float(lower.get("tax") or lower.get("vat")),
                    "total": self.to_float(lower.get("total") or lower.get("amount") or lower.get("grand_total")),
                    "currency": (str(lower.get("currency")).strip().upper() if lower.get("currency") else None),
                    "line_items": [],
                    "confidence_score": 0.95,
                }

            desc = lower.get("description") or lower.get("item") or lower.get("product")
            if desc is not None:
                grouped[key]["line_items"].append(
                    {
                        "description": str(desc).strip(),
                        "quantity": self.to_float(lower.get("quantity") or lower.get("qty")),
                        "unit_price": self.to_float(lower.get("unit_price") or lower.get("price")),
                        "amount": self.to_float(
                            lower.get("line_total") or lower.get("item_amount") or lower.get("amount")
                        ),
                    }
                )
        return list(grouped.values())

    def rule_based_extract(self, text: str) -> dict[str, Any]:
        invoice_number = self.match_first(
            text,
            [
                r"invoice\s*(?:number|no|#)[:\s#]*([A-Za-z0-9\-/]+)",
                r"inv[#:\s-]+([A-Za-z0-9\-/]+)",
            ],
        )
        invoice_date = self.match_first(
            text,
            [r"(?:invoice\s*date|date)[:\s]*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})"],
        )
        supplier_name = self.match_first(text, [r"(?:supplier|vendor|from)[:\s]+([^\n\r]+)"])
        customer_name = self.match_first(text, [r"(?:customer|bill\s*to|billed\s*to|to)[:\s]+([^\n\r]+)"])
        subtotal = self.to_float(
            self.match_first(text, [r"subtotal[:\s]*[\$€£৳₹]?\s*([0-9,]+\.\d{1,2}|[0-9,]+)"])
        )
        tax = self.to_float(
            self.match_first(text, [r"(?:tax|vat)(?:\s*\([^)]+\))?[:\s]*[\$€£৳₹]?\s*([0-9,]+\.\d{1,2}|[0-9,]+)"])
        )
        total = self.to_float(
            self.match_first(
                text,
                [r"\b(?:grand\s*total|total\s*amount|total)\b[:\s]*[\$€£৳₹]?\s*([0-9,]+\.\d{1,2}|[0-9,]+)"],
            )
        )
        currency = self.extract_currency(text)
        line_items = self.extract_line_items(text)

        populated = sum(
            1 for f in (invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax, total) if f is not None
        )
        confidence = round(min(0.95, 0.3 + populated * 0.09), 2) if populated else 0.2

        return {
            "invoice_number": invoice_number,
            "invoice_date": invoice_date,
            "supplier_name": supplier_name,
            "customer_name": customer_name,
            "subtotal": subtotal,
            "tax": tax,
            "total": total,
            "currency": currency,
            "line_items": line_items,
            "confidence_score": confidence,
        }

    def normalize_payload(self, raw: dict[str, Any]) -> dict[str, Any]:
        items = []
        for item in raw.get("line_items") or []:
            if not isinstance(item, dict) or not item.get("description"):
                continue
            items.append(
                {
                    "description": str(item["description"]).strip(),
                    "quantity": self.to_float(item.get("quantity")),
                    "unit_price": self.to_float(item.get("unit_price")),
                    "amount": self.to_float(item.get("amount")),
                }
            )
        conf = self.to_float(raw.get("confidence_score"))
        return {
            "invoice_number": (str(raw["invoice_number"]).strip() if raw.get("invoice_number") else None),
            "invoice_date": (str(raw["invoice_date"]).strip() if raw.get("invoice_date") else None),
            "supplier_name": (str(raw["supplier_name"]).strip() if raw.get("supplier_name") else None),
            "customer_name": (str(raw["customer_name"]).strip() if raw.get("customer_name") else None),
            "subtotal": self.to_float(raw.get("subtotal")),
            "tax": self.to_float(raw.get("tax")),
            "total": self.to_float(raw.get("total")),
            "currency": (str(raw["currency"]).strip().upper() if raw.get("currency") else None),
            "line_items": items,
            "confidence_score": max(0.0, min(1.0, conf if conf is not None else 0.5)),
        }

    def extract(self, doc: ExtractedDocument) -> list[dict[str, Any]]:
        """Extract one or more structured invoice records from an ExtractedDocument."""
        if doc.structured_rows:
            return [self.normalize_payload(r) for r in self.extract_from_rows(doc.structured_rows)]

        if self.provider is not None and doc.raw_text:
            try:
                llm_result = self.provider.extract_json(EXTRACTION_SYSTEM_PROMPT, doc.raw_text[:12000])
                return [self.normalize_payload(llm_result)]
            except Exception:
                pass

        return [self.normalize_payload(self.rule_based_extract(doc.raw_text))]
