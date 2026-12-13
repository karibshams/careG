from __future__ import annotations

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.database import get_db, init_db
from backend.models import Document, Invoice
from backend.schemas import (
    CrossVerifyRequest,
    DashboardStatsSchema,
    DocumentDetailSchema,
    DocumentStatusSchema,
    DocumentSummarySchema,
    InvoiceCorrectionRequest,
    InvoiceSchema,
    SearchResponse,
)
from backend.services import (
    apply_manual_correction,
    cross_verify_documents,
    get_dashboard_stats,
    process_document_job,
    requeue_stuck_documents,
    save_upload_to_disk,
    search_documents,
    to_document_summary,
)

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    requeue_stuck_documents()
    yield


app = FastAPI(
    title="Care Guide Document Intelligence API",
    description="AI-powered multi-format document processing, invoice extraction, validation, and semantic search API.",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/dashboard", response_model=DashboardStatsSchema)
def dashboard_stats(db: Session = Depends(get_db)):
    return get_dashboard_stats(db)


@app.post("/api/documents/upload", response_model=list[DocumentSummarySchema], status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    created: list[DocumentSummarySchema] = []
    for file in files:
        try:
            name, ftype, size, fhash, path = await save_upload_to_disk(file)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        doc = Document(
            filename=name,
            file_type=ftype,
            file_size=size,
            file_hash=fhash,
            storage_path=path,
            status="pending",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        background_tasks.add_task(process_document_job, doc.id)
        created.append(to_document_summary(doc))

    return created


@app.get("/api/documents", response_model=list[DocumentSummarySchema])
def list_documents(
    status: str | None = Query(default=None),
    file_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Document)
        .options(selectinload(Document.invoices), selectinload(Document.validation_errors))
        .order_by(Document.created_at.desc())
    )
    if status:
        stmt = stmt.where(Document.status == status)
    if file_type:
        stmt = stmt.where(Document.file_type == file_type.lower().lstrip("."))
    docs = db.scalars(stmt).all()
    return [to_document_summary(d) for d in docs]


@app.get("/api/documents/search", response_model=SearchResponse)
def search_docs(
    q: str | None = Query(default=None),
    mode: str = Query(default="hybrid", pattern="^(keyword|semantic|hybrid)$"),
    status: str | None = Query(default=None),
    file_type: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return search_documents(db, q=q, mode=mode, status=status, file_type=file_type, limit=limit)


@app.get("/api/documents/{document_id}", response_model=DocumentDetailSchema)
def get_document_detail(document_id: int, db: Session = Depends(get_db)):
    doc = db.scalar(
        select(Document)
        .options(
            selectinload(Document.invoices).selectinload(Invoice.line_items),
            selectinload(Document.invoices).selectinload(Invoice.validation_errors),
            selectinload(Document.validation_errors),
            selectinload(Document.processing_history),
        )
        .where(Document.id == document_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    summary = to_document_summary(doc)
    return DocumentDetailSchema(
        **summary.model_dump(),
        raw_text=doc.raw_text,
        invoices=[InvoiceSchema.model_validate(inv) for inv in doc.invoices],
        validation_errors=doc.validation_errors,
        processing_history=doc.processing_history,
    )


@app.get("/api/documents/{document_id}/status", response_model=DocumentStatusSchema)
def get_document_status(document_id: int, db: Session = Depends(get_db)):
    doc = db.scalar(
        select(Document)
        .options(selectinload(Document.processing_history))
        .where(Document.id == document_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


@app.post("/api/documents/{document_id}/reprocess", response_model=DocumentSummarySchema, status_code=202)
def reprocess_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    doc = db.scalar(
        select(Document)
        .options(selectinload(Document.invoices), selectinload(Document.validation_errors))
        .where(Document.id == document_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    doc.status = "pending"
    doc.error_message = None
    db.commit()
    db.refresh(doc)
    background_tasks.add_task(process_document_job, doc.id)
    return to_document_summary(doc)


@app.patch("/api/invoices/{invoice_id}", response_model=InvoiceSchema)
def correct_invoice(
    invoice_id: int,
    payload: InvoiceCorrectionRequest,
    db: Session = Depends(get_db),
):
    try:
        inv = apply_manual_correction(db, invoice_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return InvoiceSchema.model_validate(inv)


@app.post("/api/cross-verify")
def cross_verify(payload: CrossVerifyRequest, db: Session = Depends(get_db)):
    try:
        return cross_verify_documents(
            db,
            source_id=payload.source_document_id,
            target_id=payload.target_document_id,
            mode=payload.mode,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
