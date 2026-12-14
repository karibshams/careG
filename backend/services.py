from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ai.embeddings import EmbeddingService
from ai.extraction import InvoiceExtractor
from ai.pipeline import DocumentProcessingError, DocumentProcessor, SUPPORTED_EXTENSIONS
from ai.validation import FinancialValidator
from backend.database import SessionLocal
from backend.models import Document, Invoice, LineItem, ProcessingHistory, ValidationError
from backend.schemas import (
    DashboardStatsSchema,
    DocumentSummarySchema,
    InvoiceCorrectionRequest,
    InvoiceSchema,
    SearchResponse,
    SearchResultItem,
)


def get_upload_dir() -> Path:
    path = Path(os.getenv("UPLOAD_DIR", "./uploads")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_filename(filename: str) -> str:
    base = Path(filename or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "upload"


_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".tiff": (b"II*\x00", b"MM\x00*"),
    ".tif": (b"II*\x00", b"MM\x00*"),
    ".xlsx": (b"PK\x03\x04",),
    ".xls": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}


def validate_magic_bytes(ext: str, content: bytes, filename: str) -> None:
    """Verify file header magic bytes match the declared extension."""
    if ext == ".csv":
        if b"\x00" in content[:4096]:
            raise ValueError(f"Invalid CSV content in '{filename}' (binary bytes detected).")
        return
    sigs = _MAGIC_SIGNATURES.get(ext)
    if sigs and not any(content.startswith(sig) for sig in sigs):
        raise ValueError(f"File signature does not match extension '{ext}' for '{filename}'.")


async def save_upload_to_disk(upload: UploadFile) -> tuple[str, str, int, str, str]:
    """Validate and save an uploaded file securely. Returns (filename, file_type, size, sha256, path)."""
    original_name = _safe_filename(upload.filename or "document")
    ext = Path(original_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file format '{ext}' for '{original_name}'.")

    max_bytes = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
    content = await upload.read()
    if not content:
        raise ValueError(f"Uploaded file '{original_name}' is empty.")
    if len(content) > max_bytes:
        raise ValueError(f"Uploaded file '{original_name}' exceeds {max_bytes // (1024 * 1024)} MB limit.")

    validate_magic_bytes(ext, content, original_name)

    file_hash = hashlib.sha256(content).hexdigest()
    unique_name = f"{uuid.uuid4().hex}_{original_name}"
    dest = get_upload_dir() / unique_name
    dest.write_bytes(content)

    return original_name, ext.lstrip("."), len(content), file_hash, str(dest)


def requeue_stuck_documents(session_factory=None, spawn_workers: bool = True) -> list[int]:
    """Re-queue documents left in pending/queued/processing state on server startup."""
    factory = session_factory or SessionLocal
    db: Session = factory()
    requeued_ids: list[int] = []
    try:
        stuck = db.scalars(
            select(Document).where(Document.status.in_(("pending", "queued", "processing")))
        ).all()
        for doc in stuck:
            doc.status = "pending"
            _record_history(db, doc.id, "startup_recovery", "requeued", details="Re-queued on server startup")
            requeued_ids.append(doc.id)
        db.commit()
    finally:
        db.close()

    if spawn_workers:
        for doc_id in requeued_ids:
            threading.Thread(target=process_document_job, args=(doc_id, factory), daemon=True).start()
    return requeued_ids


def _record_history(
    db: Session, document_id: int, stage: str, status: str, duration_ms: int | None = None, details: str | None = None
) -> None:
    db.add(
        ProcessingHistory(
            document_id=document_id,
            stage=stage,
            status=status,
            duration_ms=duration_ms,
            details=details,
        )
    )


_PROCESSING_LOCK = threading.Lock()


def _existing_invoice_dicts(db: Session, exclude_doc_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Invoice, Document.file_hash)
        .join(Document, Invoice.document_id == Document.id)
        .where(Invoice.document_id != exclude_doc_id)
    ).all()
    return [
        {
            "source_key": fhash,
            "invoice_number": inv.invoice_number,
            "supplier_name": inv.supplier_name,
            "total": inv.total,
            "invoice_date": inv.invoice_date,
        }
        for inv, fhash in rows
    ]


def process_document_job(document_id: int, session_factory=None) -> None:
    """Background worker function that processes documents strictly one at a time."""
    with _PROCESSING_LOCK:
        _run_document_job(document_id, session_factory=session_factory)


def _run_document_job(document_id: int, session_factory=None) -> None:
    factory = session_factory or SessionLocal
    db: Session = factory()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            return

        doc.status = "processing"
        doc.error_message = None
        _record_history(db, doc.id, "ingestion", "started", details=f"Processing {doc.filename}")
        db.commit()

        t0 = time.perf_counter()
        extracted = DocumentProcessor().extract(doc.storage_path)
        ingest_ms = int((time.perf_counter() - t0) * 1000)
        doc.raw_text = extracted.raw_text
        doc.page_count = extracted.page_count
        doc.ocr_used = extracted.ocr_used
        _record_history(
            db,
            doc.id,
            "extraction",
            "completed",
            duration_ms=ingest_ms,
            details=f"Pages/sheets={extracted.page_count}, OCR={extracted.ocr_used}",
        )

        t1 = time.perf_counter()
        invoices_data = InvoiceExtractor().extract(extracted)
        ai_ms = int((time.perf_counter() - t1) * 1000)
        _record_history(
            db,
            doc.id,
            "ai_parsing",
            "completed",
            duration_ms=ai_ms,
            details=f"Extracted {len(invoices_data)} invoice record(s)",
        )

        # Clear any prior invoices/errors on reprocess
        for old_inv in list(doc.invoices):
            db.delete(old_inv)
        for old_err in list(doc.validation_errors):
            db.delete(old_err)
        db.flush()

        existing = _existing_invoice_dicts(db, doc.id)
        validator = FinancialValidator()
        any_review = False

        t2 = time.perf_counter()
        for inv_payload in invoices_data:
            inv_payload["source_key"] = doc.file_hash
            errors, is_dup, needs_review = validator.validate(inv_payload, existing)
            if needs_review:
                any_review = True

            inv_row = Invoice(
                document_id=doc.id,
                invoice_number=inv_payload.get("invoice_number"),
                invoice_date=inv_payload.get("invoice_date"),
                supplier_name=inv_payload.get("supplier_name"),
                customer_name=inv_payload.get("customer_name"),
                subtotal=inv_payload.get("subtotal"),
                tax=inv_payload.get("tax"),
                total=inv_payload.get("total"),
                currency=inv_payload.get("currency"),
                confidence_score=inv_payload.get("confidence_score") or 0.0,
                is_duplicate=is_dup,
                needs_review=needs_review,
            )
            for item in inv_payload.get("line_items") or []:
                inv_row.line_items.append(
                    LineItem(
                        description=item["description"],
                        quantity=item.get("quantity"),
                        unit_price=item.get("unit_price"),
                        amount=item.get("amount"),
                    )
                )
            db.add(inv_row)
            db.flush()

            for err in errors:
                db.add(
                    ValidationError(
                        document_id=doc.id,
                        invoice_id=inv_row.id,
                        rule_code=err["rule_code"],
                        severity=err["severity"],
                        field_name=err.get("field_name"),
                        message=err["message"],
                    )
                )
            existing.append(inv_payload)

        val_ms = int((time.perf_counter() - t2) * 1000)
        _record_history(db, doc.id, "validation", "completed", duration_ms=val_ms)

        embed_text = f"{doc.filename}\n{doc.raw_text or ''}"
        doc.embedding = EmbeddingService().generate(embed_text)
        doc.status = "needs_review" if any_review else "completed"
        _record_history(db, doc.id, "pipeline", doc.status, details="Processing finished")
        db.commit()

    except (DocumentProcessingError, Exception) as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = "failed"
            doc.error_message = str(exc)
            _record_history(db, doc.id, "pipeline", "failed", details=str(exc))
            db.commit()
    finally:
        db.close()


def apply_manual_correction(db: Session, invoice_id: int, payload: InvoiceCorrectionRequest) -> Invoice:
    inv = db.scalar(
        select(Invoice)
        .options(selectinload(Invoice.line_items), selectinload(Invoice.validation_errors))
        .where(Invoice.id == invoice_id)
    )
    if not inv:
        raise KeyError(f"Invoice {invoice_id} not found.")

    update_data = payload.model_dump(exclude_unset=True, exclude={"line_items"})
    for field, val in update_data.items():
        setattr(inv, field, val)

    if payload.line_items is not None:
        for old_item in list(inv.line_items):
            db.delete(old_item)
        db.flush()
        for item in payload.line_items:
            inv.line_items.append(
                LineItem(
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    amount=item.amount,
                )
            )

    inv.manually_corrected = True
    inv.confidence_score = max(inv.confidence_score, 0.95)
    db.flush()

    doc = db.get(Document, inv.document_id)
    inv_dict = {
        "source_key": doc.file_hash if doc else str(inv.document_id),
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date,
        "supplier_name": inv.supplier_name,
        "customer_name": inv.customer_name,
        "subtotal": inv.subtotal,
        "tax": inv.tax,
        "total": inv.total,
        "currency": inv.currency,
        "confidence_score": inv.confidence_score,
        "line_items": [
            {
                "description": li.description,
                "quantity": li.quantity,
                "unit_price": li.unit_price,
                "amount": li.amount,
            }
            for li in inv.line_items
        ],
    }

    for old_err in list(inv.validation_errors):
        db.delete(old_err)
    db.flush()

    existing = _existing_invoice_dicts(db, inv.document_id)
    errors, is_dup, needs_review = FinancialValidator().validate(inv_dict, existing)
    inv.is_duplicate = is_dup
    inv.needs_review = needs_review

    for err in errors:
        db.add(
            ValidationError(
                document_id=inv.document_id,
                invoice_id=inv.id,
                rule_code=err["rule_code"],
                severity=err["severity"],
                field_name=err.get("field_name"),
                message=err["message"],
            )
        )

    doc = db.get(Document, inv.document_id)
    if doc:
        doc.status = "needs_review" if needs_review else "completed"
        _record_history(
            db,
            doc.id,
            "manual_correction",
            "completed",
            details=f"Invoice {inv.id} corrected; remaining issues={len(errors)}",
        )

    db.commit()
    db.refresh(inv)
    return inv


def to_document_summary(doc: Document) -> DocumentSummarySchema:
    return DocumentSummarySchema(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size=doc.file_size,
        status=doc.status,
        page_count=doc.page_count,
        ocr_used=doc.ocr_used,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        invoice_count=len(doc.invoices),
        error_count=sum(1 for e in doc.validation_errors if not e.resolved),
    )


def search_documents(
    db: Session,
    q: str | None = None,
    mode: str = "hybrid",
    status: str | None = None,
    file_type: str | None = None,
    limit: int = 20,
) -> SearchResponse:
    stmt = (
        select(Document)
        .options(
            selectinload(Document.invoices).selectinload(Invoice.line_items),
            selectinload(Document.invoices).selectinload(Invoice.validation_errors),
            selectinload(Document.validation_errors),
        )
        .order_by(Document.created_at.desc())
    )
    if status:
        stmt = stmt.where(Document.status == status)
    if file_type:
        stmt = stmt.where(Document.file_type == file_type.lower().lstrip("."))

    docs = list(db.scalars(stmt).all())
    query = (q or "").strip()

    if not query:
        items = [
            SearchResultItem(
                document=to_document_summary(d),
                score=1.0,
                match_type="filter",
                invoices=[InvoiceSchema.model_validate(inv) for inv in d.invoices],
            )
            for d in docs[:limit]
        ]
        return SearchResponse(query=q, mode=mode, total=len(items), results=items)

    q_lower = query.lower()
    embedder = EmbeddingService()
    query_vec = embedder.generate(query) if mode in {"semantic", "hybrid"} else None
    is_pg = db.get_bind().dialect.name == "postgresql"

    if mode == "semantic" and is_pg:
        pg_stmt = (
            select(Document, (1 - Document.embedding.cosine_distance(query_vec)).label("sim"))
            .options(
                selectinload(Document.invoices).selectinload(Invoice.line_items),
                selectinload(Document.invoices).selectinload(Invoice.validation_errors),
                selectinload(Document.validation_errors),
            )
            .where(Document.embedding.is_not(None))
        )
        if status:
            pg_stmt = pg_stmt.where(Document.status == status)
        if file_type:
            pg_stmt = pg_stmt.where(Document.file_type == file_type.lower().lstrip("."))
        pg_stmt = pg_stmt.order_by(Document.embedding.cosine_distance(query_vec)).limit(limit)
        rows = db.execute(pg_stmt).all()
        items = [
            SearchResultItem(
                document=to_document_summary(doc),
                score=round(float(sim or 0.0), 4),
                match_type="semantic",
                invoices=[InvoiceSchema.model_validate(inv) for inv in doc.invoices],
            )
            for doc, sim in rows
        ]
        return SearchResponse(query=q, mode=mode, total=len(items), results=items)

    scored: list[SearchResultItem] = []
    for doc in docs:
        haystack = " ".join(
            [
                doc.filename or "",
                doc.raw_text or "",
                " ".join(
                    f"{i.invoice_number or ''} {i.supplier_name or ''} {i.customer_name or ''}"
                    for i in doc.invoices
                ),
            ]
        ).lower()
        kw_hit = q_lower in haystack

        sem_score = 0.0
        if query_vec is not None and doc.embedding:
            sem_score = EmbeddingService.cosine_similarity(query_vec, list(doc.embedding))

        if mode == "keyword":
            if not kw_hit:
                continue
            score = 1.0
            mtype = "keyword"
        elif mode == "semantic":
            score = round(sem_score, 4)
            mtype = "semantic"
        else:
            score = round((0.6 if kw_hit else 0.0) + 0.4 * max(0.0, sem_score), 4)
            mtype = "hybrid" if kw_hit else "semantic"
            if not kw_hit and sem_score < 0.05:
                continue

        scored.append(
            SearchResultItem(
                document=to_document_summary(doc),
                score=score,
                match_type=mtype,
                invoices=[InvoiceSchema.model_validate(inv) for inv in doc.invoices],
            )
        )

    scored.sort(key=lambda x: x.score, reverse=True)
    limited = scored[:limit]
    return SearchResponse(query=q, mode=mode, total=len(limited), results=limited)


def cross_verify_documents(db: Session, source_id: int, target_id: int, mode: str) -> dict[str, Any]:
    src = db.scalar(select(Document).options(selectinload(Document.invoices)).where(Document.id == source_id))
    tgt = db.scalar(select(Document).options(selectinload(Document.invoices)).where(Document.id == target_id))
    if not src or not tgt:
        raise KeyError("Source or target document not found.")

    def _to_dicts(doc: Document) -> list[dict[str, Any]]:
        return [
            {
                "invoice_number": i.invoice_number,
                "invoice_date": i.invoice_date,
                "supplier_name": i.supplier_name,
                "customer_name": i.customer_name,
                "subtotal": i.subtotal,
                "tax": i.tax,
                "total": i.total,
                "currency": i.currency,
            }
            for i in doc.invoices
        ]

    result = FinancialValidator().compare_invoices(_to_dicts(src), _to_dicts(tgt), mode=mode)
    result["source_filename"] = src.filename
    result["target_filename"] = tgt.filename
    return result


def get_dashboard_stats(db: Session) -> DashboardStatsSchema:
    docs = list(
        db.scalars(
            select(Document)
            .options(selectinload(Document.invoices), selectinload(Document.validation_errors))
            .order_by(Document.created_at.desc())
        ).all()
    )
    by_type: dict[str, int] = {}
    total_invoices = 0
    total_errors = 0

    for d in docs:
        by_type[d.file_type] = by_type.get(d.file_type, 0) + 1
        total_invoices += len(d.invoices)
        total_errors += sum(1 for e in d.validation_errors if not e.resolved)

    return DashboardStatsSchema(
        total_documents=len(docs),
        completed_documents=sum(1 for d in docs if d.status == "completed"),
        processing_documents=sum(1 for d in docs if d.status in {"pending", "processing"}),
        failed_documents=sum(1 for d in docs if d.status == "failed"),
        needs_review_documents=sum(1 for d in docs if d.status == "needs_review"),
        total_invoices=total_invoices,
        total_validation_errors=total_errors,
        by_file_type=by_type,
        recent_activity=[
            {
                "id": d.id,
                "filename": d.filename,
                "file_type": d.file_type,
                "status": d.status,
                "updated_at": d.updated_at.isoformat(),
            }
            for d in docs[:8]
        ],
    )
