from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessingError, DocumentProcessor
from ai.providers import get_llm_provider
from tests.conftest import make_csv, make_digital_pdf, make_xls, make_xlsx

load_dotenv()


def _build_dataset(root: Path) -> tuple[list[dict], list[dict]]:
    valid_docs: list[dict] = []

    pdf_specs = [
        ("pdf_01_acme.pdf", "INV-2001", "2026-01-05", "Acme Medical", "Care Guide", 150.0, 15.0, 165.0, "USD", 1),
        ("pdf_02_biohealth.pdf", "INV-2002", "2026-01-12", "BioHealth Inc", "Care Guide", 400.0, 40.0, 440.0, "EUR", 2),
        ("pdf_03_medcore.pdf", "INV-2003", "2026-01-18", "MedCore Ltd", "North Clinic", 250.0, 25.0, 275.0, "GBP", 1),
        ("pdf_04_dhakamed.pdf", "INV-2004", "2026-01-22", "Dhaka Pharma", "Care Guide", 1000.0, 150.0, 1150.0, "BDT", 2),
        ("pdf_05_apex.pdf", "INV-2005", "2026-02-02", "Apex Diagnostics", "South Wing", 320.0, 32.0, 352.0, "USD", 1),
        ("pdf_06_zenith.pdf", "INV-2006", "2026-02-09", "Zenith Surgical", "Care Guide", 500.0, 50.0, 550.0, "USD", 1),
        ("pdf_07_nova.pdf", "INV-2007", "2026-02-15", "Nova Labs", "Care Guide", 180.0, 18.0, 198.0, "EUR", 1),
        ("pdf_08_partial.pdf", "INV-2008", None, None, None, None, None, 95.0, "USD", 1),
    ]
    for fname, num, dt, sup, cust, sub, tax, tot, cur, pages in pdf_specs:
        lines = [f"Invoice Number: {num}"]
        if dt:
            lines.append(f"Invoice Date: {dt}")
        if sup:
            lines.append(f"Supplier: {sup}")
        if cust:
            lines.append(f"Customer: {cust}")
        if sub is not None:
            lines.append(f"Subtotal: {sub:.2f}")
        if tax is not None:
            lines.append(f"Tax: {tax:.2f}")
        lines.append(f"Total: {tot:.2f} {cur}")
        page_list = ["\n".join(lines)] + (["Page 2: Terms Net 30."] if pages == 2 else [])
        valid_docs.append(
            {
                "name": fname,
                "kind": "pdf",
                "path": make_digital_pdf(root / fname, page_list),
                "expected": {
                    "invoice_number": num,
                    "invoice_date": dt,
                    "supplier_name": sup,
                    "customer_name": cust,
                    "subtotal": sub,
                    "tax": tax,
                    "total": tot,
                    "currency": cur,
                },
            }
        )

    for idx in range(1, 7):
        num = f"INV-XLSX-{idx}"
        sup = f"VendorX-{idx}"
        sub, tax, tot = float(100 * idx), float(10 * idx), float(110 * idx)
        sheets = {
            "Invoices": [
                {
                    "invoice_number": num,
                    "invoice_date": f"2026-03-0{idx}",
                    "supplier_name": sup,
                    "customer_name": "Care Guide",
                    "subtotal": sub,
                    "tax": tax,
                    "total": tot,
                    "currency": "USD",
                }
            ]
        }
        if idx % 2 == 0:
            sheets["Summary"] = [{"note": "Multi-sheet test"}]
        valid_docs.append(
            {
                "name": f"xlsx_{idx}.xlsx",
                "kind": "xlsx",
                "path": make_xlsx(root / f"xlsx_{idx}.xlsx", sheets),
                "expected": {
                    "invoice_number": num,
                    "invoice_date": f"2026-03-0{idx}",
                    "supplier_name": sup,
                    "customer_name": "Care Guide",
                    "subtotal": sub,
                    "tax": tax,
                    "total": tot,
                    "currency": "USD",
                },
            }
        )

    for idx in range(1, 5):
        num = f"INV-CSV-{idx}"
        sup = f"CsvSupply-{idx}"
        sub, tax, tot = float(50 * idx), float(5 * idx), float(55 * idx)
        valid_docs.append(
            {
                "name": f"csv_{idx}.csv",
                "kind": "csv",
                "path": make_csv(
                    root / f"csv_{idx}.csv",
                    [
                        {
                            "invoice_number": num,
                            "invoice_date": f"2026-04-0{idx}",
                            "supplier_name": sup,
                            "customer_name": "Care Guide",
                            "subtotal": sub,
                            "tax": tax,
                            "total": tot,
                            "currency": "EUR",
                        }
                    ],
                ),
                "expected": {
                    "invoice_number": num,
                    "invoice_date": f"2026-04-0{idx}",
                    "supplier_name": sup,
                    "customer_name": "Care Guide",
                    "subtotal": sub,
                    "tax": tax,
                    "total": tot,
                    "currency": "EUR",
                },
            }
        )

    for idx in range(1, 3):
        num = f"INV-XLS-{idx}"
        sup = f"LegacyXls-{idx}"
        sub, tax, tot = float(200 * idx), float(20 * idx), float(220 * idx)
        valid_docs.append(
            {
                "name": f"xls_{idx}.xls",
                "kind": "xls",
                "path": make_xls(
                    root / f"xls_{idx}.xls",
                    {
                        "Sheet1": [
                            {
                                "invoice_number": num,
                                "invoice_date": f"2026-05-0{idx}",
                                "supplier_name": sup,
                                "customer_name": "Care Guide",
                                "subtotal": sub,
                                "tax": tax,
                                "total": tot,
                                "currency": "GBP",
                            }
                        ]
                    },
                ),
                "expected": {
                    "invoice_number": num,
                    "invoice_date": f"2026-05-0{idx}",
                    "supplier_name": sup,
                    "customer_name": "Care Guide",
                    "subtotal": sub,
                    "tax": tax,
                    "total": tot,
                    "currency": "GBP",
                },
            }
        )

    corrupted_docs = [
        {"name": "corrupt_1.pdf", "bytes": b"%PDF-1.4\ncorrupted-body"},
        {"name": "corrupt_2.xlsx", "bytes": b"not-a-zip"},
        {"name": "corrupt_3.png", "bytes": b"not-a-png"},
        {"name": "empty_4.pdf", "bytes": b""},
    ]
    for item in corrupted_docs:
        p = root / item["name"]
        p.write_bytes(item["bytes"])
        item["path"] = p

    fixtures_dir = Path(__file__).parent / "fixtures"
    if fixtures_dir.exists():
        import json

        for exp_path in sorted(fixtures_dir.glob("*.expected.json")):
            data_path = Path(str(exp_path).removesuffix(".expected.json"))
            if data_path.exists():
                exp_data = json.loads(exp_path.read_text(encoding="utf-8"))
                valid_docs.append(
                    {
                        "name": f"fixture:{data_path.name}",
                        "kind": data_path.suffix.lstrip("."),
                        "path": data_path,
                        "expected": {
                            k: exp_data.get(k)
                            for k in (
                                "invoice_number",
                                "invoice_date",
                                "supplier_name",
                                "customer_name",
                                "subtotal",
                                "tax",
                                "total",
                                "currency",
                            )
                        },
                    }
                )

    dummy_dir = Path(__file__).parent / "fixtures" / "dummy"
    if dummy_dir.exists():
        import json

        for fname in ("invoices.csv", "ledger.xlsx", "invoice_A_digital.pdf", "invoice_C_wrong_total.pdf"):
            fpath = dummy_dir / fname
            epath = dummy_dir / f"{fname}.expected.json"
            if fpath.exists() and epath.exists():
                edata = json.loads(epath.read_text(encoding="utf-8"))
                exp = edata["invoices"][0] if "invoices" in edata else edata
                valid_docs.append(
                    {
                        "name": f"dummy:{fname}",
                        "kind": fpath.suffix.lstrip("."),
                        "path": fpath,
                        "expected": {
                            k: exp.get(k)
                            for k in (
                                "invoice_number",
                                "invoice_date",
                                "supplier_name",
                                "customer_name",
                                "subtotal",
                                "tax",
                                "total",
                                "currency",
                            )
                        },
                    }
                )

    return valid_docs, corrupted_docs


def _evaluate_group(docs: list[dict], processor: DocumentProcessor, extractor: InvoiceExtractor) -> dict:
    succeeded = 0
    failed = 0
    matched_fields = 0
    total_fields = 0
    timings_ms: list[float] = []

    for item in docs:
        t0 = time.perf_counter()
        try:
            doc = processor.extract(item["path"])
            invoices = extractor.extract(doc)
            elapsed = (time.perf_counter() - t0) * 1000
            timings_ms.append(elapsed)
            succeeded += 1
            got = invoices[0]
            for k, exp_v in item["expected"].items():
                total_fields += 1
                if got.get(k) == exp_v:
                    matched_fields += 1
        except DocumentProcessingError:
            timings_ms.append((time.perf_counter() - t0) * 1000)
            failed += 1

    total = len(docs)
    return {
        "total": total,
        "succeeded": succeeded,
        "failed": failed,
        "matched_fields": matched_fields,
        "total_fields": total_fields,
        "accuracy_pct": round((matched_fields / total_fields) * 100, 2) if total_fields else 0.0,
        "avg_time_ms": round(sum(timings_ms) / len(timings_ms), 2) if timings_ms else 0.0,
        "success_rate_pct": round((succeeded / total) * 100, 2) if total else 0.0,
        "failure_rate_pct": round((failed / total) * 100, 2) if total else 0.0,
    }


def run_evaluation(write_report: bool = True) -> dict:
    processor = DocumentProcessor()
    det_extractor = InvoiceExtractor(provider=None)
    det_extractor.provider = None

    with tempfile.TemporaryDirectory() as tmp:
        valid_docs, corrupted_docs = _build_dataset(Path(tmp))

        det_valid = _evaluate_group(valid_docs, processor, det_extractor)

        corrupted_caught = 0
        corrupted_timings: list[float] = []
        for item in corrupted_docs:
            t0 = time.perf_counter()
            try:
                processor.extract(item["path"])
            except DocumentProcessingError:
                corrupted_caught += 1
            corrupted_timings.append((time.perf_counter() - t0) * 1000)

        corrupted_stats = {
            "total": len(corrupted_docs),
            "caught_as_error": corrupted_caught,
            "unexpected_success": len(corrupted_docs) - corrupted_caught,
            "catch_rate_pct": round((corrupted_caught / len(corrupted_docs)) * 100, 2),
            "avg_time_ms": round(sum(corrupted_timings) / len(corrupted_timings), 2),
        }

        llm_provider = get_llm_provider() if os.getenv("LLM_API_KEY", "").strip() else None
        llm_pdf_stats = None
        if llm_provider is not None:
            pdf_only = [d for d in valid_docs if d["kind"] == "pdf"]
            llm_extractor = InvoiceExtractor(provider=llm_provider)
            llm_pdf_stats = _evaluate_group(pdf_only, processor, llm_extractor)

        import shutil, json

        has_tess = bool(shutil.which("tesseract") or os.getenv("TESSERACT_CMD", "").strip())
        ocr_stats = None
        dummy_dir = Path(__file__).parent / "fixtures" / "dummy"
        if has_tess and dummy_dir.exists():
            ocr_docs = []
            for fname in ("invoice_A_scanned.pdf", "invoice_B_photo.png"):
                fpath = dummy_dir / fname
                epath = dummy_dir / f"{fname}.expected.json"
                if fpath.exists() and epath.exists():
                    edata = json.loads(epath.read_text(encoding="utf-8"))
                    ocr_docs.append(
                        {
                            "name": f"dummy:{fname}",
                            "kind": fpath.suffix.lstrip("."),
                            "path": fpath,
                            "expected": {
                                k: edata.get(k)
                                for k in (
                                    "invoice_number",
                                    "invoice_date",
                                    "supplier_name",
                                    "customer_name",
                                    "subtotal",
                                    "tax",
                                    "total",
                                    "currency",
                                )
                            },
                        }
                    )
            if ocr_docs:
                ocr_stats = _evaluate_group(ocr_docs, processor, det_extractor)

        results = {
            "deterministic_valid": det_valid,
            "corrupted_handling": corrupted_stats,
            "llm_pdf_only": llm_pdf_stats,
            "ocr_dummy": ocr_stats,
        }

        if write_report:
            _write_markdown_report(results)

        return results


def _write_markdown_report(results: dict) -> None:
    dv = results["deterministic_valid"]
    cs = results["corrupted_handling"]
    llm = results["llm_pdf_only"]

    lines = [
        "# Evaluation Report",
        "",
        "Measured on a 24-document synthetic labeled dataset (`python -m tests.evaluate`):",
        "- **Valid Documents (20):** 8 PDFs (including multi-page and partial-field), 6 XLSX (including multi-sheet), 4 CSV, 2 XLS (`xlwt`).",
        "- **Intentionally Corrupted / Empty Documents (4):** corrupted PDF, corrupted XLSX, corrupted PNG, empty 0-byte PDF.",
        "",
        "## 1. Deterministic Path — Valid Documents (20 docs)",
        "",
        "| Metric | Measured Value |",
        "| :--- | :--- |",
        f"| Total Valid Documents | {dv['total']} |",
        f"| Succeeded | {dv['succeeded']} |",
        f"| Failed | {dv['failed']} |",
        f"| Field Extraction Accuracy | {dv['accuracy_pct']}% ({dv['matched_fields']} / {dv['total_fields']} fields) |",
        f"| Average Processing Time | {dv['avg_time_ms']} ms |",
        f"| Document Success Rate | {dv['success_rate_pct']}% |",
        f"| Document Failure Rate | {dv['failure_rate_pct']}% |",
        "",
        "## 2. Intentionally Corrupted Documents (4 docs)",
        "",
        "| Metric | Measured Value |",
        "| :--- | :--- |",
        f"| Total Corrupted Documents | {cs['total']} |",
        f"| Safely Caught (`DocumentProcessingError`) | {cs['caught_as_error']} |",
        f"| Unexpected Success | {cs['unexpected_success']} |",
        f"| Corrupted Catch Rate | {cs['catch_rate_pct']}% |",
        f"| Average Failure Detection Time | {cs['avg_time_ms']} ms |",
        "",
        "## 3. Groq LLM Path — PDF Documents (8 docs)",
        "",
    ]
    if llm is None:
        lines.append("Skipped (`LLM_API_KEY` not set in environment).")
    else:
        lines.extend(
            [
                "| Metric | Measured Value |",
                "| :--- | :--- |",
                f"| Provider / Model | `{os.getenv('LLM_PROVIDER', 'groq')}` / `{os.getenv('LLM_MODEL', 'llama-3.1-8b-instant')}` |",
                f"| Total PDF Documents | {llm['total']} |",
                f"| Succeeded | {llm['succeeded']} |",
                f"| Failed | {llm['failed']} |",
                f"| Field Extraction Accuracy | {llm['accuracy_pct']}% ({llm['matched_fields']} / {llm['total_fields']} fields) |",
                f"| Average Processing Time | {llm['avg_time_ms']} ms |",
                f"| Document Success Rate | {llm['success_rate_pct']}% |",
            ]
        )

    lines.extend(
        [
            "",
            "## 4. OCR Dummy Files (`invoice_A_scanned.pdf`, `invoice_B_photo.png`)",
            "",
        ]
    )
    ocr = results.get("ocr_dummy")
    if ocr is None:
        lines.append("Skipped (`tesseract` binary not available on PATH in this environment).")
    else:
        lines.extend(
            [
                "| Metric | Measured Value |",
                "| :--- | :--- |",
                f"| Total OCR Documents | {ocr['total']} |",
                f"| Succeeded | {ocr['succeeded']} |",
                f"| Field Extraction Accuracy | {ocr['accuracy_pct']}% ({ocr['matched_fields']} / {ocr['total_fields']} fields) |",
                f"| Average Processing Time | {ocr['avg_time_ms']} ms |",
            ]
        )

    lines.extend(
        [
            "",
            "## 5. Limitations",
            "",
            "- **Synthetic clean data:** All 20 valid documents were synthetically generated with clean, consistent layouts rather than noisy real-world vendor invoices.",
            "- **OCR not included in score:** Scanned PDF and image (`JPG`/`PNG`/`TIFF`) OCR accuracy was not included in this evaluation score.",
            "- **LLM run limited to 8 PDFs:** Only the 8 digital PDFs were evaluated with the Groq LLM (`llama-3.1-8b-instant`); spreadsheet formats (`XLSX`, `CSV`, `XLS`) were evaluated via the deterministic structured-row path only.",
            "- **Corrupted files reported separately:** The 4 intentionally corrupted/empty files are reported in Section 2 (`Corrupted Catch Rate`) rather than folded into valid-document extraction accuracy.",
        ]
    )

    Path("EVALUATION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    out = run_evaluation(write_report=True)
    print(out)
