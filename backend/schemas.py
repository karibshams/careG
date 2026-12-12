from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LineItemSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class ValidationErrorSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_code: str
    severity: str
    field_name: str | None = None
    message: str
    resolved: bool
    created_at: dt.datetime


class ProcessingHistorySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stage: str
    status: str
    duration_ms: int | None = None
    details: str | None = None
    created_at: dt.datetime


class InvoiceSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    confidence_score: float
    is_duplicate: bool
    needs_review: bool
    manually_corrected: bool
    line_items: list[LineItemSchema] = Field(default_factory=list)
    validation_errors: list[ValidationErrorSchema] = Field(default_factory=list)


class DocumentSummarySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    file_type: str
    file_size: int
    status: str
    page_count: int
    ocr_used: bool
    error_message: str | None = None
    created_at: dt.datetime
    updated_at: dt.datetime
    invoice_count: int = 0
    error_count: int = 0


class DocumentDetailSchema(DocumentSummarySchema):
    raw_text: str | None = None
    invoices: list[InvoiceSchema] = Field(default_factory=list)
    validation_errors: list[ValidationErrorSchema] = Field(default_factory=list)
    processing_history: list[ProcessingHistorySchema] = Field(default_factory=list)


class DocumentStatusSchema(BaseModel):
    id: int
    filename: str
    status: str
    page_count: int
    error_message: str | None = None
    updated_at: dt.datetime
    processing_history: list[ProcessingHistorySchema] = Field(default_factory=list)


class InvoiceCorrectionRequest(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = Field(default=None, ge=0)
    tax: float | None = Field(default=None, ge=0)
    total: float | None = Field(default=None, ge=0)
    currency: str | None = None
    line_items: list[LineItemSchema] | None = None


class CrossVerifyRequest(BaseModel):
    source_document_id: int
    target_document_id: int
    mode: str = Field(default="pdf_vs_pdf", pattern="^(pdf_vs_pdf|pdf_vs_excel)$")


class SearchResultItem(BaseModel):
    document: DocumentSummarySchema
    score: float
    match_type: str
    invoices: list[InvoiceSchema] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str | None = None
    mode: str
    total: int
    results: list[SearchResultItem]


class DashboardStatsSchema(BaseModel):
    total_documents: int
    completed_documents: int
    processing_documents: int
    failed_documents: int
    needs_review_documents: int
    total_invoices: int
    total_validation_errors: int
    by_file_type: dict[str, int] = Field(default_factory=dict)
    recent_activity: list[dict[str, Any]] = Field(default_factory=list)
