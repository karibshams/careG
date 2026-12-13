# Evaluation Report

Measured on a 24-document synthetic labeled dataset (`python -m tests.evaluate`):
- **Valid Documents (20):** 8 PDFs (including multi-page and partial-field), 6 XLSX (including multi-sheet), 4 CSV, 2 XLS (`xlwt`).
- **Intentionally Corrupted / Empty Documents (4):** corrupted PDF, corrupted XLSX, corrupted PNG, empty 0-byte PDF.

## 1. Deterministic Path — Valid Documents (20 docs)

| Metric | Measured Value |
| :--- | :--- |
| Total Valid Documents | 20 |
| Succeeded | 20 |
| Failed | 0 |
| Field Extraction Accuracy | 100.0% (160 / 160 fields) |
| Average Processing Time | 22.62 ms |
| Document Success Rate | 100.0% |
| Document Failure Rate | 0.0% |

## 2. Intentionally Corrupted Documents (4 docs)

| Metric | Measured Value |
| :--- | :--- |
| Total Corrupted Documents | 4 |
| Safely Caught (`DocumentProcessingError`) | 4 |
| Unexpected Success | 0 |
| Corrupted Catch Rate | 100.0% |
| Average Failure Detection Time | 38.31 ms |

## 3. Groq LLM Path — PDF Documents (8 docs)

| Metric | Measured Value |
| :--- | :--- |
| Provider / Model | `groq` / `llama-3.1-8b-instant` |
| Total PDF Documents | 8 |
| Succeeded | 8 |
| Failed | 0 |
| Field Extraction Accuracy | 100.0% (64 / 64 fields) |
| Average Processing Time | 766.56 ms |
| Document Success Rate | 100.0% |

## 4. Limitations

- **Synthetic clean data:** All 20 valid documents were synthetically generated with clean, consistent layouts rather than noisy real-world vendor invoices.
- **OCR not included in score:** Scanned PDF and image (`JPG`/`PNG`/`TIFF`) OCR accuracy was not included in this evaluation score.
- **LLM run limited to 8 PDFs:** Only the 8 digital PDFs were evaluated with the Groq LLM (`llama-3.1-8b-instant`); spreadsheet formats (`XLSX`, `CSV`, `XLS`) were evaluated via the deterministic structured-row path only.
- **Corrupted files reported separately:** The 4 intentionally corrupted/empty files are reported in Section 2 (`Corrupted Catch Rate`) rather than folded into valid-document extraction accuracy.
