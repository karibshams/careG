# Evaluation Report

Measured on a 31-document labeled dataset (`python -m tests.evaluate`):
- **Valid Documents (27):** 20 synthetic (8 PDFs, 6 XLSX, 4 CSV, 2 XLS), 3 fixture files (`tests/fixtures/`), and 4 non-OCR dummy files (`tests/fixtures/dummy/`).
- **Intentionally Corrupted / Empty Documents (4):** corrupted PDF, corrupted XLSX, corrupted PNG, empty 0-byte PDF.

## 1. Deterministic Path — Valid Documents (27 docs)

| Metric | Measured Value |
| :--- | :--- |
| Total Valid Documents | 27 |
| Succeeded | 27 |
| Failed | 0 |
| Field Extraction Accuracy | 100.0% (216 / 216 fields) |
| Average Processing Time | 9.49 ms |
| Document Success Rate | 100.0% |
| Document Failure Rate | 0.0% |

## 2. Intentionally Corrupted Documents (4 docs)

| Metric | Measured Value |
| :--- | :--- |
| Total Corrupted Documents | 4 |
| Safely Caught (`DocumentProcessingError`) | 4 |
| Unexpected Success | 0 |
| Corrupted Catch Rate | 100.0% |
| Average Failure Detection Time | 19.12 ms |

## 3. Groq LLM Path — PDF Documents (11 docs)

| Metric | Measured Value |
| :--- | :--- |
| Provider / Model | `groq` / `llama-3.1-8b-instant` |
| Total PDF Documents | 11 |
| Succeeded | 11 |
| Failed | 0 |
| Field Extraction Accuracy | 100.0% (88 / 88 fields) |
| Average Processing Time | 356.47 ms |
| Document Success Rate | 100.0% |

## 4. OCR Dummy Files (`invoice_A_scanned.pdf`, `invoice_B_photo.png`)

| Metric | Measured Value |
| :--- | :--- |
| Total OCR Documents | 2 |
| Succeeded | 2 |
| Field Extraction Accuracy | 87.5% (14 / 16 fields) |
| Average Processing Time | 1299.87 ms |

*(OCR accuracy depends on image quality, skew, lighting, and noise.)*

## 5. Limitations

- **Synthetic clean data:** All 20 valid documents were synthetically generated with clean, consistent layouts rather than noisy real-world vendor invoices.
- **OCR not included in score:** Scanned PDF and image (`JPG`/`PNG`/`TIFF`) OCR accuracy was not included in this evaluation score.
- **LLM run limited to 8 PDFs:** Only the 8 digital PDFs were evaluated with the Groq LLM (`llama-3.1-8b-instant`); spreadsheet formats (`XLSX`, `CSV`, `XLS`) were evaluated via the deterministic structured-row path only.
- **Corrupted files reported separately:** The 4 intentionally corrupted/empty files are reported in Section 2 (`Corrupted Catch Rate`) rather than folded into valid-document extraction accuracy.
