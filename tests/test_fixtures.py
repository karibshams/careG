from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessor
from ai.validation import FinancialValidator

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _discover_fixtures() -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    if not FIXTURES_DIR.exists():
        return pairs
    for expected_path in sorted(FIXTURES_DIR.glob("*.expected.json")):
        data_path = Path(str(expected_path).removesuffix(".expected.json"))
        if data_path.exists():
            pairs.append((data_path, expected_path))
    return pairs


@pytest.mark.parametrize("data_path,expected_path", _discover_fixtures(), ids=lambda p: p.name)
def test_fixture_matches_expected_json(data_path: Path, expected_path: Path):
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    doc = DocumentProcessor().extract(data_path)
    extractor = InvoiceExtractor(provider=None)
    extractor.provider = None
    invoices = extractor.extract(doc)
    assert len(invoices) >= 1

    got = invoices[0]
    for field in (
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "subtotal",
        "tax",
        "total",
        "currency",
    ):
        if field in expected:
            assert got.get(field) == expected[field], f"{data_path.name} mismatch on {field}"

    if "needs_review" in expected:
        _, _, needs_review = FinancialValidator().validate(got, [])
        assert needs_review is expected["needs_review"]
