# Care Guide — AI-Powered Document Intelligence System

An end-to-end document processing, invoice extraction, financial validation, cross-document verification, and semantic search system built with **FastAPI**, **React + Vite**, **PostgreSQL (`pgvector`)**, **PyMuPDF**, **Tesseract OCR**, **fastembed**, and configurable LLM providers (**Groq**, **OpenAI**, **Anthropic**).

---

## Live Demo

- **Frontend (Vercel):** https://care-g-seven.vercel.app
- **Backend API Docs (Swagger):** https://careg-backend.onrender.com/docs
- **Health Check:** https://careg-backend.onrender.com/api/health (`/api/health`)

> **Note:** The backend runs on Render's free tier, which sleeps after inactivity; the first request after sleep can take about a minute to wake up.

---

## Features

- **Multi-Format Ingestion:** Supports `PDF` (digital, scanned, multi-page), `JPG`, `JPEG`, `PNG`, `TIFF`, `XLSX`, `XLS` (multi-sheet), and `CSV`, with safe handling of empty or corrupted files.
- **OOP AI Pipeline (`ai/`):**
  - `DocumentProcessor`: Unified ingestion with baseline-grouped PDF table text extraction, image preprocessing (grayscale, upscale, median denoise, auto-deskew, contrast, threshold), layout-aware Tesseract OCR (`--psm 6`), and fuzzy invoice-sheet detection.
  - `InvoiceExtractor`: Extracts `invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, `line_items`, and per-field confidence without inventing missing values (`null` when unavailable).
  - `FinancialValidator`: Checks central required fields, numeric validity, `qty * unit_price == amount` (`LINE_AMOUNT_MISMATCH`), `subtotal == sum(line_items)`, `total == subtotal + tax`, source-scoped duplicate detection, and PDF-vs-PDF / PDF-vs-Excel cross-verification.
  - `EmbeddingService`: Generates 384-d embeddings via **`fastembed` (`BAAI/bge-small-en-v1.5`)** by default for `pgvector` semantic search, with `local-hash` kept only as a test fallback (and optional `openai` / `sentence-transformers`).
- **Provider Switching:** Switch between `groq`, `openai`, and `anthropic` via environment variables (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`). OCR, spreadsheet parsing, and deterministic extraction also work without an API key.
- **FastAPI Backend (`backend/`):** Non-blocking uploads with `BackgroundTasks`, sequential single-document processing lock, startup recovery for stuck jobs, manual invoice/line-item corrections, failed-job reprocessing, keyword/semantic/hybrid search, and Swagger UI (`/docs`).
- **React Dashboard (`frontend/`):** Overview metrics, drag-and-drop multi-file upload with format validation and per-file progress, inline editable invoice & line-items table, colour-coded status/severity badges, hybrid search, and cross-document verification.

---

## Repository Structure

```text
careG/
├── frontend/                  # React + Vite + CSS dashboard & Vitest tests
├── backend/                   # FastAPI REST API, SQLAlchemy models, services
├── ai/                        # OOP document processing, extraction, validation, embeddings
├── tests/                     # Pytest suite, fixtures (tests/fixtures/), evaluation script
├── .github/workflows/ci.yml   # GitHub Actions CI pipeline
├── Dockerfile                 # Python 3.11-slim + Tesseract + pre-cached fastembed
├── .dockerignore
├── .env.example
├── requirements.txt
├── pytest.ini
├── README.md
├── ARCHITECTURE.md
├── DEPLOYMENT.md
└── EVALUATION.md
```

---

## Local Setup & Development

### 1. Prerequisites
- Python 3.11+
- Node.js 20+
- Tesseract OCR (`tesseract-ocr` on Linux/macOS or Windows installer on `PATH`)
- PostgreSQL 15+ with `pgvector` (or SQLite for local development)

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
cp .env.example .env.local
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
| `PATCH` | `/api/invoices/{id}` | Apply manual invoice/line-item corrections & re-run validation |
| `GET` | `/api/documents/search` | Search (`mode=keyword \| semantic \| hybrid`) |
| `POST` | `/api/cross-verify` | Compare two documents (`pdf_vs_pdf` or `pdf_vs_excel`) |

---

## Testing & Evaluation Summary

### Automated Tests (`python -m pytest -v -rs`)
- **Windows terminal (with Tesseract installed):** **`37 passed, 1 skipped, 0 failed`** (`test_postgres_pgvector_crud_and_search` skipped locally when `DATABASE_URL` is SQLite).
- **PostgreSQL `pgvector` verification:** `test_postgres_pgvector_crud_and_search` runs in GitHub Actions CI against the `pgvector/pgvector:pg16` service container.
- **Frontend (`npm test` & `npm run build`):** `3 passed` (`Vitest`) and production bundle built (`Vite`).

### Labeled Evaluation (`python -m tests.evaluate`)
See [EVALUATION.md](EVALUATION.md) for the full measured report:
- **Deterministic Valid (`27` documents):** `100.0%` field accuracy (`216 / 216` fields), `9.49 ms` avg, `100.0%` success rate.
- **Intentionally Corrupted / Empty (`4` documents):** `100.0%` caught (`4 / 4`), `19.12 ms` avg.
- **Groq LLM (`llama-3.1-8b-instant`, `11` PDFs):** `100.0%` field accuracy (`88 / 88` fields), `356.47 ms` avg.
- **OCR Dummy Files (`invoice_A_scanned.pdf`, `invoice_B_photo.png`):** `87.5%` field accuracy (`14 / 16` fields), `1299.87 ms` avg. OCR accuracy depends on image quality (skew, lighting, vignette, noise).

---

## Known Limitations

- **Render Free RAM (512 MB):** Heavy or high-resolution OCR workloads can exceed Render free tier's 512 MB memory limit.
- **Ephemeral File Storage:** Uploaded files stored on Render (`/tmp/uploads`) are lost on container restart or redeploy, so old documents cannot be reprocessed after a restart.
- **In-Process Background Jobs:** Jobs run in-process via FastAPI `BackgroundTasks` and execute strictly one document at a time (`_PROCESSING_LOCK`); on server startup, `requeue_stuck_documents()` re-queues any documents left in `pending`, `queued`, or `processing` state.
- **OCR Sensitivity:** OCR extraction accuracy depends on image quality, skew, lighting, and background noise.
- **Database Verification:** Live PostgreSQL `pgvector` behaviour was verified in GitHub Actions CI rather than on a local Windows PostgreSQL instance.

---

## Walkthrough Recording Instructions
1. Open the dashboard (`http://localhost:5173` or `https://care-g-seven.vercel.app`) and show the **Overview** summary cards.
2. Drag and drop a multi-page/digital PDF, a scanned PDF or photo, an Excel ledger (`.xlsx`), and a corrupted file simultaneously.
3. Show **Documents** status transitions (`pending` -> `processing` -> `completed` / `needs_review` / `failed`).
4. Open a `needs_review` invoice, inspect **Validation Errors**, edit fields or line-item rows inline, click **Save Correction**, and show the updated validation state.
5. Demonstrate **Search** (`keyword`, `semantic`, and `hybrid` modes) and **Cross-Verify** (`PDF vs PDF` and `PDF vs Excel`).
6. Trigger **Reprocess** on a document and show `/docs` Swagger UI.

---

## AI-Assisted Development Disclosure

- **Tools Used:** **Antigravity coding agent**, **Claude**, and **Gemini** were used for architecture planning, prompt drafting, boilerplate scaffolding, test authoring, and code/documentation review.
- **Human Verification:** I tested, reviewed, and verified all application behaviour, tests, and fixes myself; all test counts and evaluation metrics reported in this repository come from real local and CI runs.
- **LLM Extraction Prompt (`ai/extraction.py` — `EXTRACTION_SYSTEM_PROMPT`):**

```text
You are an invoice information extraction engine.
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
- confidence_score must be between 0.0 and 1.0.
```

## Deployment & Architecture
See [DEPLOYMENT.md](DEPLOYMENT.md) for free-tier deployment steps and [ARCHITECTURE.md](ARCHITECTURE.md) for system design.
