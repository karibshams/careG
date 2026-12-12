# System Architecture

## High-Level Architecture Diagram

```mermaid
flowchart LR
    UI["React + Vite Frontend"] -->|REST JSON / Multipart| API["FastAPI Backend"]
    API -->|Queue Job| BG["BackgroundTasks Worker"]
    API -->|SQL / Vector Query| DB[("PostgreSQL + pgvector")]
    BG --> ING["DocumentProcessor (PyMuPDF, Tesseract, Pandas/OpenPyXL)"]
    ING --> EXT["InvoiceExtractor (Groq / OpenAI / Anthropic / Rules)"]
    EXT --> VAL["FinancialValidator (Math, Duplicates, Cross-Verify)"]
    VAL --> EMB["EmbeddingService (384-d Vectors)"]
    EMB --> DB
```

---

## Component Responsibilities

### 1. Frontend (`frontend/`)
- Built with React 18, Vite, and vanilla CSS.
- Validates supported file extensions client-side before upload.
- Polls document statuses automatically while any document is `pending` or `processing`.
- Provides views for Overview, Documents, Document Detail (with validation errors, manual correction form, raw text, and processing history), Search (`keyword`, `semantic`, `hybrid`), and Cross-Document Verification (`pdf_vs_pdf`, `pdf_vs_excel`).

### 2. Backend (`backend/`)
- **Framework:** FastAPI with Pydantic v2 validation and automatic OpenAPI/Swagger documentation (`/docs`).
- **Non-Blocking Uploads:** `POST /api/documents/upload` persists uploaded files safely (sanitized filenames, SHA-256 hash, size limit) and queues `process_document_job` via FastAPI `BackgroundTasks`.
- **Background Job Limitations:** `BackgroundTasks` runs in-process inside the web worker. If the server restarts mid-job, pending/processing tasks are lost and must be re-queued via `POST /api/documents/{id}/reprocess`. For high-throughput production workloads, replacing `BackgroundTasks` with a persistent broker (Redis + Celery/BullMQ) is recommended.

### 3. AI Pipeline (`ai/`, OOP Design)
- **`DocumentProcessor` (`ai/pipeline.py`):** Routes by extension; extracts digital PDF text page-by-page with `PyMuPDF` (streaming-friendly for ~1000-page PDFs), falls back to `Tesseract OCR` with image preprocessing on scanned PDFs/images, and parses multi-sheet Excel/CSV via `openpyxl`/`xlrd`/`pandas`.
- **`BaseLLMProvider` (`ai/providers.py`):** Environment-driven adapter supporting `groq`, `openai`, and `anthropic`.
- **`InvoiceExtractor` (`ai/extraction.py`):** Extracts structured invoice JSON (`null` for missing values). Uses LLM when `LLM_API_KEY` is set, and deterministic/structured row parsing otherwise.
- **`FinancialValidator` (`ai/validation.py`):** Checks required fields, numeric validity, line-item math, subtotal/tax/total consistency, duplicate invoices (using composite supplier + invoice number + total/date evidence), and cross-document comparison.
- **`EmbeddingService` (`ai/embeddings.py`):** Generates 384-dimensional vectors via OpenAI or deterministic offline `local-hash` projection.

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
1. User uploads files -> `POST /api/documents/upload` validates extensions, saves files, creates `documents` rows (`status="pending"`), and returns `202 Accepted`.
2. Background worker sets `status="processing"`, runs `DocumentProcessor` -> `InvoiceExtractor` -> `FinancialValidator` -> `EmbeddingService`, writes `invoices`, `line_items`, `validation_errors`, and `processing_history`, and sets `status` to `completed`, `needs_review`, or `failed`.
3. Frontend polls `/api/documents` and loads `/api/documents/{id}` for inspection, manual corrections (`PATCH /api/invoices/{id}`), or reprocessing (`POST /api/documents/{id}/reprocess`).
