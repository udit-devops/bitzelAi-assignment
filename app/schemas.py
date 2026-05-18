from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RowPayload(BaseModel):
    serial_no: int | None = None
    date: str | None = None
    shift: str | None = None
    employee_no: str | None = None
    operation_code: str | None = None
    machine_no: str | None = None
    work_order_no: str | None = None
    quantity_produced: int | None = None
    time_taken_hours: float | None = None


class RecordOut(BaseModel):
    id: int
    document_id: int
    row_index: int
    data: dict[str, Any]
    confidence: dict[str, float]
    validation: list[dict[str, Any]]
    extraction_notes: str | None = None
    is_reviewed: bool
    low_confidence_fields: list[str] = Field(default_factory=list)

    class Config:
        from_attributes = True


class DocumentSummary(BaseModel):
    id: int
    original_filename: str
    status: str
    created_at: str
    processed_at: str | None
    record_count: int = 0
    validation_issue_count: int = 0
    needs_review_count: int = 0


class DocumentDetail(BaseModel):
    id: int
    original_filename: str
    status: str
    error_message: str | None
    created_at: str
    processed_at: str | None
    records: list[RecordOut]


class RecordUpdateItem(BaseModel):
    id: int
    data: dict[str, Any]


class SaveReviewBody(BaseModel):
    records: list[RecordUpdateItem]


class SearchQuery(BaseModel):
    q: str | None = None
    machine_no: str | None = None
    employee_no: str | None = None
    work_order_no: str | None = None
    document_id: int | None = None


class DashboardStats(BaseModel):
    total_uploads: int
    ready_documents: int
    failed_documents: int
    total_records: int
    records_with_validation_failures: int
    records_needing_review: int
    shift_summary: list[dict[str, Any]]
    quantity_by_shift: list[dict[str, Any]]
    top_machines: list[dict[str, Any]]
    total_quantity_produced: int
    total_hours: float
