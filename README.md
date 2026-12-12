# Care Guide — AI-Powered Document Intelligence System

An end-to-end document processing, invoice extraction, financial validation, cross-document verification, and semantic search system built with **FastAPI**, **React + Vite**, **PostgreSQL (`pgvector`)**, **PyMuPDF**, **Tesseract OCR**, and configurable LLM providers (**Groq**, **OpenAI**, **Anthropic**).

---

## Features

- **Multi-Format Ingestion:** Supports `PDF` (digital, scanned, multi-page), `JPG`, `JPEG`, `PNG`, `TIFF`, `XLSX`, `XLS` (multi-sheet), and `CSV`, with safe handling of empty or corrupted files.
- **OOP AI Pipeline (`ai/`):**
  - `DocumentProcessor`: Unified ingestion with image preprocessing (grayscale, autocontrast, sharpening, thresholding) and Tesseract OCR.
  - `InvoiceExtractor`: Extracts `invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, `line_items`, and `confidence_score` without inventing missing values (`null` when unavailable).
  - `FinancialValidator`: Detects missing fields, invalid numbers, line-item math errors, subtotal/tax/total mismatches, duplicate invoices, and runs PDF-vs-PDF and PDF-vs-Excel cross-verification.
  - `EmbeddingService`: Generates 384-dim embeddings (OpenAI or offline `local-hash`) for `pgvector` semantic search.
- **Provider Switching:** Switch between `groq`, `openai`, and `anthropic` via environment variables (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`). OCR, spreadsheet parsing, and deterministic extraction also work without an API key.
- **FastAPI Backend (`backend/`):** Non-blocking uploads with `BackgroundTasks`, processing status/history tracking, manual invoice corrections, failed-job reprocessing, keyword & semantic search, and Swagger UI (`/docs`).
- **React Dashboard (`frontend/`):** Overview metrics, multi-file upload with format validation, live status polling, validation error review, manual correction editor, hybrid search, and cross-document verification.

---

## Repository Structure

```text
careG/
├── frontend/                  # React + Vite + CSS dashboard & Vitest tests
├── backend/                   # FastAPI REST API, SQLAlchemy models, services
├── ai/                        # OOP document processing, extraction, validation, embeddings
├── tests/                     # Pytest suite + labeled synthetic evaluation script
├── .github/workflows/ci.yml   # GitHub Actions CI pipeline
├── .env.example
├── requirements.txt
├── pytest.ini
├── README.md
├── ARCHITECTURE.md
└── DEPLOYMENT.md
```

---

## Local Setup & Development

### 1. Prerequisites
- Python 3.11+
- Node.js 20+ (for frontend dev/build/tests)
- Tesseract OCR (`tesseract-ocr` on Linux/macOS or Windows installer)
- PostgreSQL 15+ with `pgvector` (or SQLite fallback for local testing)

### 2. Backend & AI Setup
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn backend.main:app --reload --port 8000
```
API docs (Swagger): `http://localhost:8000/docs`

### 3. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Dashboard: `http://localhost:5173`

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/dashboard` | Document & validation summary metrics |
| `POST` | `/api/documents/upload` | Multi-file upload (`202 Accepted`, queued in background) |
| `GET` | `/api/documents` | List documents (filter by `status`, `file_type`) |
| `GET` | `/api/documents/{id}` | Full document details, raw text, invoices, errors, history |
| `GET` | `/api/documents/{id}/status` | Processing status and stage history |
| `POST` | `/api/documents/{id}/reprocess` | Re-queue failed or existing document for processing |
| `PATCH` | `/api/invoices/{id}` | Apply manual corrections & re-run validation |
| `GET` | `/api/documents/search` | Search (`mode=keyword \| semantic \| hybrid`) |
| `POST` | `/api/cross-verify` | Compare two documents (`pdf_vs_pdf` or `pdf_vs_excel`) |

---

## Testing & Measured Evaluation Results

### Automated Tests (`pytest`)
```bash
python -m pytest -v
```
- **Result:** `17 passed, 0 failed` (`2.27s`), covering digital PDFs, multi-page PDFs, scanned PDF OCR, JPG/PNG/TIFF OCR, XLSX/XLS/CSV, multi-sheet workbooks, corrupted/empty files, invoice extraction, missing fields, financial validation, duplicate detection, PDF-vs-PDF, PDF-vs-Excel, API endpoints, manual corrections, reprocessing, DB operations, and keyword/semantic search.

### Labeled Dataset Evaluation (`python -m tests.evaluate`)
Evaluated on a 6-document synthetic labeled dataset (digital PDF, multi-page PDF, XLSX, CSV, PNG with mocked OCR, and 1 corrupted PDF):
- **Total Documents:** `6` (`5` succeeded, `1` expected failure caught)
- **Extraction Accuracy:** `100.0%` (`40 / 40` fields matched)
- **Average Processing Time:** `25.54 ms` per document
- **Document Success Rate:** `83.33%` (`5 / 6`)
- **Document Failure Rate:** `16.67%` (`1 / 6` intentional corrupted PDF)

---

## Walkthrough Recording Instructions
1. Start the FastAPI backend (`uvicorn backend.main:app --reload`) and React frontend (`npm run dev`).
2. Open `http://localhost:5173` and show the **Overview** dashboard.
3. Upload a multi-page PDF, an Excel ledger (`.xlsx`), and a corrupted file simultaneously.
4. Show **Documents** status transitions (`pending` -> `completed` / `needs_review` / `failed`).
5. Open a `needs_review` invoice, inspect **Validation Errors**, apply a **Manual Correction**, and show the status updating to `completed`.
6. Demonstrate **Search** (`keyword` and `semantic` modes) and **Cross-Verify** (`PDF vs Excel`).
7. Trigger **Reprocess** on a document and show `/docs` Swagger UI.

## AI-Assisted Development Disclosure
- **LLM Extraction Prompt (`ai/extraction.py`):** Instructs the configured LLM (`groq`, `openai`, or `anthropic`) to extract strict invoice JSON, normalize dates to `YYYY-MM-DD`, return `null` for missing fields without inventing values, and output a `0.0–1.0` confidence score.
- **Development Assistance:** AI coding assistance was used to scaffold modules, write unit/integration tests, and draft documentation. All code and tests were executed and verified locally.

## Deployment
See [DEPLOYMENT.md](DEPLOYMENT.md) for free-tier deployment instructions (Vercel, Render, Supabase PostgreSQL, Groq) and [ARCHITECTURE.md](ARCHITECTURE.md) for system design.
