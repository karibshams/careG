# System Architecture

## High-Level Processing Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend"] -->|REST JSON / Multipart| API["FastAPI Backend"]
    API -->|Queue Job| BG["BackgroundTasks Worker (Sequential Lock)"]
    API -->|SQL / Vector Query| DB[("PostgreSQL + pgvector")]
    BG --> ING["DocumentProcessor (PyMuPDF, Tesseract, Pandas/OpenPyXL)"]
    ING --> EXT["InvoiceExtractor (Groq / OpenAI / Anthropic / Rules)"]
    EXT --> VAL["FinancialValidator (Math, Duplicates, Cross-Verify)"]
    VAL --> EMB["EmbeddingService (fastembed 384-d)"]
    EMB --> DB
```

## Deployment Architecture

```mermaid
flowchart LR
    V["Vercel (React + Vite)"] -->|HTTPS REST| R["Render (Docker: FastAPI + Tesseract + fastembed)"]
    R -->|SQL + pgvector| S[("Supabase (PostgreSQL + pgvector)")]
    R -->|HTTPS JSON| G["Groq API (LLM Provider)"]
```

---

## Component Responsibilities

### 1. Frontend (`frontend/`)
- Built with React 18, Vite, and plain CSS (single `--accent` variable, colour-coded status and error-severity badges, responsive mobile layout).
- Supports drag-and-drop multi-file upload with client-side extension validation and per-file progress polling while any document is `pending` or `processing`.
- Provides views for Overview (live `/api/dashboard` metrics), Documents, Document Detail (inline editable invoice fields and line-items table with Add/Delete Row, Save, Cancel, raw text, and processing history), Search (`keyword`, `semantic`, `hybrid`), and Cross-Document Verification (`pdf_vs_pdf`, `pdf_vs_excel`).

### 2. Backend (`backend/`)
- **Framework:** FastAPI with Pydantic v2 validation, environment-configured `CORS_ORIGINS`, and OpenAPI/Swagger documentation (`/docs`).
- **Non-Blocking Uploads & Security:** `POST /api/documents/upload` validates extension, size (`MAX_UPLOAD_MB`), and file header magic bytes, sanitizes filenames, computes SHA-256 `file_hash`, creates `documents` rows (`status="pending"`), and queues `process_document_job` via FastAPI `BackgroundTasks`.
- **Background Jobs & Startup Recovery:** Background jobs run in-process and are serialized by `_PROCESSING_LOCK` (`threading.Lock`) so documents are processed strictly one at a time to bound peak memory. On server startup, `lifespan` calls `requeue_stuck_documents()` to reset any documents left in `pending`, `queued`, or `processing` state and re-queue them. For multi-worker production scale, a persistent broker (Redis + Celery/BullMQ) is recommended.

### 3. AI Pipeline (`ai/`, OOP Design)
- **`DocumentProcessor` (`ai/pipeline.py`):** Routes by extension; extracts digital PDF text grouped by horizontal word baseline (`page.get_text("words")`) so multi-column tables stay on one row; OCRs scanned PDFs page-by-page with immediate pixmap cleanup and preprocesses images (grayscale, upscale, median denoise, auto-deskew, contrast, threshold) before layout-aware Tesseract (`--psm 6`); detects invoice-like spreadsheets via fuzzy header matching and skips non-invoice sheets.
- **`BaseLLMProvider` (`ai/providers.py`):** Environment-driven adapter supporting `groq`, `openai`, and `anthropic`.
- **`InvoiceExtractor` (`ai/extraction.py`):** Extracts structured invoice JSON (`null` for missing values). Uses the configured LLM when `LLM_API_KEY` is set, and field-by-field regex / right-to-left line-item parsing (stopping at totals lines) or structured spreadsheet parsing otherwise, with OCR-only symbol cleaning when `doc.ocr_used` is `True`.
- **`FinancialValidator` (`ai/validation.py`):** Checks all 8 central `REQUIRED_FIELDS`, numeric validity, `qty * unit_price == amount` (`LINE_AMOUNT_MISMATCH`), `subtotal == sum(line_items)` (skipping derived subtotal errors when line items are incomplete), and `total == subtotal + tax`. Duplicates are scoped strictly to a **single source** (`(source_key, invoice_number, supplier_name, total)` within one file or a re-uploaded identical SHA-256 `file_hash`); the same invoice appearing across different files is expected and goes to cross-verification (`compare_invoices`) rather than being flagged as a duplicate.
- **`EmbeddingService` (`ai/embeddings.py`):** Generates 384-dimensional embeddings via **`fastembed` (`BAAI/bge-small-en-v1.5`)** by default (pre-cached in `Dockerfile`), with `local-hash` kept only as a test fallback and optional `openai` / `sentence-transformers` support.

---

## Database Schema (PostgreSQL + `pgvector`)

```mermaid
erDiagram
    documents ||--o{ invoices : contains
    documents ||--o{ validation_errors : logs
    documents ||--o{ processing_history : tracks
    invoices ||--o{ line_items : has
    invoices ||--o{ validation_errors : flags

    documents {
        int id PK
        string filename
        string file_type
        int file_size
        string file_hash
        string storage_path
        string status
        text raw_text
        vector embedding
        int page_count
        bool ocr_used
        text error_message
        datetime created_at
        datetime updated_at
    }
    invoices {
        int id PK
        int document_id FK
        string invoice_number
        string invoice_date
        string supplier_name
        string customer_name
        float subtotal
        float tax
        float total
        string currency
        float confidence_score
        bool is_duplicate
        bool needs_review
        bool manually_corrected
    }
    line_items {
        int id PK
        int invoice_id FK
        string description
        float quantity
        float unit_price
        float amount
    }
    validation_errors {
        int id PK
        int document_id FK
        int invoice_id FK
        string rule_code
        string severity
        string field_name
        text message
        bool resolved
    }
    processing_history {
        int id PK
        int document_id FK
        string stage
        string status
        int duration_ms
        text details
    }
```

### API Communication Flow
1. User uploads files -> `POST /api/documents/upload` validates extensions/magic bytes, saves files, creates `documents` rows (`status="pending"`), and returns `202 Accepted`.
2. Background worker acquires `_PROCESSING_LOCK`, sets `status="processing"`, runs `DocumentProcessor` -> `InvoiceExtractor` -> `FinancialValidator` -> `EmbeddingService`, writes `invoices`, `line_items`, `validation_errors`, and `processing_history`, and sets `status` to `completed`, `needs_review`, or `failed`.
3. Frontend polls `/api/documents` and loads `/api/documents/{id}` for inspection, inline invoice/line-item corrections (`PATCH /api/invoices/{id}`), or reprocessing (`POST /api/documents/{id}/reprocess`).
