from __future__ import annotations

import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessingError, DocumentProcessor
from tests.conftest import make_csv, make_digital_pdf, make_image, make_xlsx


def run_evaluation() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        dataset = [
            {
                "name": "digital_invoice_1.pdf",
                "path": make_digital_pdf(
                    root / "digital_invoice_1.pdf",
                    [
                        "Invoice Number: INV-1001\nInvoice Date: 2026-01-05\n"
                        "Supplier: MedSupply Ltd\nCustomer: Care Guide\n"
                        "Subtotal: 150.00\nTax: 15.00\nTotal: 165.00 USD"
                    ],
                ),
                "expected": {
                    "invoice_number": "INV-1001",
                    "invoice_date": "2026-01-05",
                    "supplier_name": "MedSupply Ltd",
                    "customer_name": "Care Guide",
                    "subtotal": 150.0,
                    "tax": 15.0,
                    "total": 165.0,
                    "currency": "USD",
                },
                "expect_fail": False,
            },
            {
                "name": "multipage_invoice_2.pdf",
                "path": make_digital_pdf(
                    root / "multipage_invoice_2.pdf",
                    [
                        "Invoice Number: INV-1002\nInvoice Date: 2026-01-12\n"
                        "Supplier: BioHealth Inc\nCustomer: Care Guide\n"
                        "Subtotal: 400.00\nTax: 40.00\nTotal: 440.00 EUR",
                        "Page 2: Notes and wire instructions.",
                    ],
                ),
                "expected": {
                    "invoice_number": "INV-1002",
                    "invoice_date": "2026-01-12",
                    "supplier_name": "BioHealth Inc",
                    "customer_name": "Care Guide",
                    "subtotal": 400.0,
                    "tax": 40.0,
                    "total": 440.0,
                    "currency": "EUR",
                },
                "expect_fail": False,
            },
            {
                "name": "ledger_3.xlsx",
                "path": make_xlsx(
                    root / "ledger_3.xlsx",
                    {
                        "Invoices": [
                            {
                                "invoice_number": "INV-1003",
                                "invoice_date": "2026-02-01",
                                "supplier_name": "LabCore",
                                "customer_name": "Care Guide",
                                "subtotal": 300.0,
                                "tax": 30.0,
                                "total": 330.0,
                                "currency": "USD",
                            }
                        ]
                    },
                ),
                "expected": {
                    "invoice_number": "INV-1003",
                    "invoice_date": "2026-02-01",
                    "supplier_name": "LabCore",
                    "customer_name": "Care Guide",
                    "subtotal": 300.0,
                    "tax": 30.0,
                    "total": 330.0,
                    "currency": "USD",
                },
                "expect_fail": False,
            },
            {
                "name": "receipts_4.csv",
                "path": make_csv(
                    root / "receipts_4.csv",
                    [
                        {
                            "invoice_number": "INV-1004",
                            "invoice_date": "2026-02-14",
                            "supplier_name": "PharmaDirect",
                            "customer_name": "Care Guide",
                            "subtotal": 80.0,
                            "tax": 8.0,
                            "total": 88.0,
                            "currency": "GBP",
                        }
                    ],
                ),
                "expected": {
                    "invoice_number": "INV-1004",
                    "invoice_date": "2026-02-14",
                    "supplier_name": "PharmaDirect",
                    "customer_name": "Care Guide",
                    "subtotal": 80.0,
                    "tax": 8.0,
                    "total": 88.0,
                    "currency": "GBP",
                },
                "expect_fail": False,
            },
            {
                "name": "corrupted_5.pdf",
                "path": (root / "corrupted_5.pdf"),
                "expected": None,
                "expect_fail": True,
            },
        ]
        (root / "corrupted_5.pdf").write_bytes(b"corrupt-bytes")

        # Also include an image OCR case (mocking Tesseract binary if absent locally)
        img_path = make_image(root / "scan_6.png", "PNG")
        dataset.append(
            {
                "name": "scan_6.png",
                "path": img_path,
                "expected": {
                    "invoice_number": "INV-1006",
                    "invoice_date": "2026-02-20",
                    "supplier_name": "ScanVendor",
                    "customer_name": "Care Guide",
                    "subtotal": 50.0,
                    "tax": 5.0,
                    "total": 55.0,
                    "currency": "USD",
                },
                "expect_fail": False,
                "mock_ocr": (
                    "Invoice Number: INV-1006\nInvoice Date: 2026-02-20\n"
                    "Supplier: ScanVendor\nCustomer: Care Guide\n"
                    "Subtotal: 50.00\nTax: 5.00\nTotal: 55.00 USD"
                ),
            }
        )

        total_docs = len(dataset)
        succeeded = 0
        failed = 0
        expected_failures_caught = 0
        timings_ms: list[float] = []
        matched_fields = 0
        total_fields = 0

        for item in dataset:
            t0 = time.perf_counter()
            try:
                if item.get("mock_ocr"):
                    with patch("ai.pipeline.pytesseract.image_to_string", return_value=item["mock_ocr"]):
                        doc = DocumentProcessor().extract(item["path"])
                else:
                    doc = DocumentProcessor().extract(item["path"])
                invoices = InvoiceExtractor().extract(doc)
                elapsed = (time.perf_counter() - t0) * 1000
                timings_ms.append(elapsed)
                succeeded += 1

                if item["expected"]:
                    got = invoices[0]
                    for k, exp_v in item["expected"].items():
                        total_fields += 1
                        if got.get(k) == exp_v:
                            matched_fields += 1
            except DocumentProcessingError:
                elapsed = (time.perf_counter() - t0) * 1000
                timings_ms.append(elapsed)
                failed += 1
                if item["expect_fail"]:
                    expected_failures_caught += 1

        accuracy = round((matched_fields / total_fields) * 100, 2) if total_fields else 0.0
        avg_ms = round(sum(timings_ms) / len(timings_ms), 2) if timings_ms else 0.0
        success_rate = round((succeeded / total_docs) * 100, 2)
        failure_rate = round((failed / total_docs) * 100, 2)

        return {
            "total_documents": total_docs,
            "succeeded": succeeded,
            "failed": failed,
            "expected_failures_caught": expected_failures_caught,
            "matched_fields": matched_fields,
            "total_fields": total_fields,
            "extraction_accuracy_pct": accuracy,
            "avg_processing_time_ms": avg_ms,
            "document_success_rate_pct": success_rate,
            "document_failure_rate_pct": failure_rate,
        }


if __name__ == "__main__":
    metrics = run_evaluation()
    for k, v in metrics.items():
        print(f"{k}: {v}")
