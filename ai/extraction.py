from __future__ import annotations

import re
from typing import Any

from ai.pipeline import DocumentProcessor, ExtractedDocument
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
    """Structured invoice extractor supporting LLM providers, spreadsheets, and field-by-field fallbacks."""

    CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT", "₹": "INR"}
    TABLE_HEADER_WORDS = {"description", "item", "product", "service", "qty", "quantity", "unit price", "price", "rate", "amount"}
    SUMMARY_LINE_RE = re.compile(r"^\s*(?:sub\s*total|subtotal|tax|vat|gst|grand\s*total|total\s*amount|total|amount\s*due|balance|invoice|date|supplier|vendor|customer|bill\s*to|---)", re.IGNORECASE)

    def __init__(self, provider: BaseLLMProvider | None = None) -> None:
        self.provider = provider if provider is not None else get_llm_provider()

    @staticmethod
    def to_float(value: Any) -> float | None:
        """Parse US (1,200.00), European (1.200,00 / 1200,50), and currency-prefixed numbers."""
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return round(float(value), 2)

        raw = re.sub(r"[$€£৳₹\sA-Za-z]", "", str(value)).strip()
        if not raw:
            return None

        # European format: 1.200,50 or 1200,50
        if "," in raw and "." in raw:
            if raw.rfind(",") > raw.rfind("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        elif "," in raw:
            parts = raw.split(",")
            if len(parts[-1]) in (1, 2) and len(parts) == 2:
                raw = raw.replace(",", ".")
            else:
                raw = raw.replace(",", "")

        try:
            return round(float(raw), 2)
        except ValueError:
            return None

    @staticmethod
    def match_with_confidence(text: str, patterns: list[str]) -> tuple[str | None, float]:
        """Try primary and fallback patterns in order; return (value, confidence)."""
        for idx, pattern in enumerate(patterns):
            try:
                match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
                if match:
                    val = match.group(1).strip()
                    if val:
                        return val, (0.95 if idx == 0 else 0.72)
            except Exception:
                continue
        return None, 0.0

    def extract_currency(self, text: str) -> tuple[str | None, float]:
        code_match = re.search(r"\b(USD|EUR|GBP|BDT|INR|CAD|AUD)\b", text, re.IGNORECASE)
        if code_match:
            return code_match.group(1).upper(), 0.95
        for sym, code in self.CURRENCY_SYMBOLS.items():
            if sym in text:
                return code, 0.8
        return None, 0.0

    @classmethod
    def _is_table_header(cls, line: str) -> bool:
        low = line.lower()
        hits = sum(1 for w in cls.TABLE_HEADER_WORDS if w in low)
        return hits >= 2 and not re.search(r"\d+\.\d{2}", line)

    TOTALS_STOP_RE = re.compile(
        r"\b(?:sub\s*total|subtotal|tax(?:\s*\([^)]*\))?|vat|gst|grand\s*total|total\s*amount|amount\s*due|balance\s*due|total)\b",
        re.IGNORECASE,
    )

    def extract_line_items(self, text: str) -> list[dict[str, Any]]:
        """Parse line-item rows from the right (ending in >= 3 numeric tokens), stopping at totals."""
        items: list[dict[str, Any]] = []
        num_token_re = re.compile(r"[\$€£৳₹]?\d[\d.,]*")
        in_table = False

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            cleaned = re.sub(r"[|_}]+", " ", line).strip(" |_-.,}")
            if not cleaned:
                continue
            if self._is_table_header(cleaned):
                in_table = True
                continue
            if self.TOTALS_STOP_RE.search(cleaned):
                if in_table:
                    break
                continue
            if self.SUMMARY_LINE_RE.match(cleaned):
                in_table = False
                continue

            matches = list(num_token_re.finditer(cleaned))
            if len(matches) >= 3:
                qty_m, price_m, amt_m = matches[-3], matches[-2], matches[-1]
                trailing = cleaned[amt_m.end() :].strip(" |_-.,}")
                desc = cleaned[: qty_m.start()].strip(" |_-.")
                if not trailing and desc and re.search(r"[A-Za-z]", desc):
                    items.append(
                        {
                            "description": desc,
                            "quantity": self.to_float(qty_m.group(0)),
                            "unit_price": self.to_float(price_m.group(0)),
                            "amount": self.to_float(amt_m.group(0)),
                            "unparsed": False,
                        }
                    )
                    continue

            if in_table and re.search(r"[A-Za-z]{2,}", cleaned) and re.search(r"\d", cleaned):
                items.append(
                    {
                        "description": cleaned.strip(" |_-."),
                        "quantity": None,
                        "unit_price": None,
                        "amount": None,
                        "unparsed": True,
                    }
                )
        return items

    def extract_from_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert structured spreadsheet rows into normalized invoice records."""
        if not rows:
            return []

        grouped: dict[str, dict[str, Any]] = {}
        for idx, row in enumerate(rows):
            canon = {DocumentProcessor._canonical_header(k): v for k, v in row.items() if k != "_sheet"}
            inv_num = canon.get("invoice_number")
            desc = canon.get("description")
            has_line_item = desc is not None and str(desc).strip() != ""
            key = str(inv_num).strip() if (inv_num is not None and has_line_item) else f"ROW-{idx + 1}"

            if key not in grouped:
                rec = {
                    "invoice_number": str(inv_num).strip() if inv_num is not None else None,
                    "invoice_date": str(canon.get("invoice_date") or "").strip() or None,
                    "supplier_name": str(canon.get("supplier_name") or "").strip() or None,
                    "customer_name": str(canon.get("customer_name") or "").strip() or None,
                    "subtotal": self.to_float(canon.get("subtotal")),
                    "tax": self.to_float(canon.get("tax")),
                    "total": self.to_float(canon.get("total")),
                    "currency": (str(canon.get("currency")).strip().upper() if canon.get("currency") else None),
                    "line_items": [],
                    "confidence_score": 0.95,
                    "field_confidence": {},
                }
                for f in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"):
                    rec["field_confidence"][f] = 0.95 if rec[f] is not None else 0.0
                grouped[key] = rec

            desc = canon.get("description")
            if desc is not None and str(desc).strip():
                grouped[key]["line_items"].append(
                    {
                        "description": str(desc).strip(),
                        "quantity": self.to_float(canon.get("quantity")),
                        "unit_price": self.to_float(canon.get("unit_price")),
                        "amount": self.to_float(canon.get("amount")),
                        "unparsed": False,
                    }
                )
        return list(grouped.values())

    def rule_based_extract(self, text: str) -> dict[str, Any]:
        """Extract each field independently with fallbacks and per-field confidence."""
        inv_num, c_num = self.match_with_confidence(
            text,
            [
                r"invoice\s*(?:number|no|id|#)[:\s#]*([A-Za-z0-9\-/]+)",
                r"\binv[#:\s-]+([A-Za-z0-9\-/]+)",
            ],
        )
        inv_date, c_date = self.match_with_confidence(
            text,
            [
                r"(?:invoice\s*date|issue\s*date|date)[:\s]*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})",
                r"\b(\d{4}-\d{2}-\d{2})\b",
            ],
        )
        supplier, c_sup = self.match_with_confidence(
            text,
            [r"(?:supplier|vendor|seller|from)[:\s]+([^\n\r]+)"],
        )
        customer, c_cust = self.match_with_confidence(
            text,
            [r"(?:customer|client|bill\s*to|billed\s*to)[:\s]+([^\n\r]+)"],
        )
        sub_raw, c_sub = self.match_with_confidence(
            text,
            [r"\b(?:sub\s*total|subtotal|net\s*amount)\b[:\s]*[\$€£৳₹]?\s*([0-9][0-9.,]*)"],
        )
        tax_raw, c_tax = self.match_with_confidence(
            text,
            [r"\b(?:tax|vat|gst)\b(?:\s*\([^)]+\))?[:\s]*[\$€£৳₹]?\s*([0-9][0-9.,]*)"],
        )
        tot_raw, c_tot = self.match_with_confidence(
            text,
            [
                r"\b(?:grand\s*total|total\s*amount|amount\s*due|total)\b[:\s]*[\$€£৳₹]?\s*([0-9][0-9.,]*)",
            ],
        )
        currency, c_cur = self.extract_currency(text)
        line_items = self.extract_line_items(text)

        field_confidence = {
            "invoice_number": c_num,
            "invoice_date": c_date,
            "supplier_name": c_sup,
            "customer_name": c_cust,
            "subtotal": c_sub,
            "tax": c_tax,
            "total": c_tot,
            "currency": c_cur,
        }
        non_zero = [v for v in field_confidence.values() if v > 0]
        confidence = round(sum(non_zero) / len(field_confidence), 2) if non_zero else 0.0

        return {
            "invoice_number": inv_num,
            "invoice_date": inv_date,
            "supplier_name": supplier,
            "customer_name": customer,
            "subtotal": self.to_float(sub_raw),
            "tax": self.to_float(tax_raw),
            "total": self.to_float(tot_raw),
            "currency": currency,
            "line_items": line_items,
            "confidence_score": confidence,
            "field_confidence": field_confidence,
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
                    "unparsed": bool(item.get("unparsed", False)),
                }
            )
        conf = self.to_float(raw.get("confidence_score"))
        field_conf = raw.get("field_confidence") or {}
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
            "field_confidence": field_conf,
        }

    _OCR_JUNK_CHARS = " \t\r\n|_}{[]~`'\".,;:-"

    @classmethod
    def clean_ocr_text_field(cls, value: str | None) -> str | None:
        """Strip stray OCR symbols, collapse spaces, and drop non-alphanumeric tokens."""
        if value is None:
            return None
        tokens = [
            tok.strip(cls._OCR_JUNK_CHARS)
            for tok in str(value).split()
        ]
        kept = [tok for tok in tokens if tok and re.search(r"[A-Za-z0-9]", tok)]
        cleaned = " ".join(kept).strip(cls._OCR_JUNK_CHARS)
        return cleaned or None

    @classmethod
    def apply_ocr_field_cleaning(cls, record: dict[str, Any]) -> dict[str, Any]:
        """Clean text fields on OCR-extracted records without altering digital/spreadsheet values."""
        for field in ("invoice_number", "supplier_name", "customer_name", "currency"):
            if record.get(field) is not None:
                record[field] = cls.clean_ocr_text_field(record[field])
        for item in record.get("line_items") or []:
            if item.get("description") is not None:
                item["description"] = cls.clean_ocr_text_field(item["description"]) or item["description"]
        return record

    def extract(self, doc: ExtractedDocument) -> list[dict[str, Any]]:
        """Extract one or more structured invoice records from an ExtractedDocument."""
        if doc.structured_rows:
            return [self.normalize_payload(r) for r in self.extract_from_rows(doc.structured_rows)]

        records: list[dict[str, Any]] | None = None
        if self.provider is not None and doc.raw_text:
            try:
                llm_result = self.provider.extract_json(EXTRACTION_SYSTEM_PROMPT, doc.raw_text[:12000])
                records = [self.normalize_payload(llm_result)]
            except Exception:
                records = None

        if records is None:
            records = [self.normalize_payload(self.rule_based_extract(doc.raw_text))]

        if doc.ocr_used:
            return [self.apply_ocr_field_cleaning(r) for r in records]
        return records
