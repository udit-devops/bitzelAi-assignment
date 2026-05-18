from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, DocumentStatus, OperationalRecord
from app.schemas import DashboardStats, DocumentDetail, DocumentSummary, RecordOut, SaveReviewBody
from app.services.document_tasks import process_document, save_upload_file
from app.services.validation import CONF_THRESHOLD, validate_document_records

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"status": "ok"}


def _iso(dt: datetime | None) -> str | None:
    if not dt:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"


def _record_out(rec: OperationalRecord) -> RecordOut:
    data = json.loads(rec.data_json)
    conf = json.loads(rec.confidence_json or "{}")
    val = json.loads(rec.validation_json or "[]")
    low = [k for k, v in conf.items() if float(v) < CONF_THRESHOLD]
    has_errors = any(v.get("severity") == "error" for v in val)
    if has_errors:
        for v in val:
            f = v.get("field")
            if f and f not in low:
                low.append(f)
    return RecordOut(
        id=rec.id,
        document_id=rec.document_id,
        row_index=rec.row_index,
        data=data,
        confidence=conf,
        validation=val,
        extraction_notes=rec.extraction_notes,
        is_reviewed=rec.is_reviewed,
        low_confidence_fields=sorted(set(low)),
    )


def _revalidate_document(db: Session, doc_id: int) -> None:
    recs = (
        db.query(OperationalRecord)
        .filter(OperationalRecord.document_id == doc_id)
        .order_by(OperationalRecord.row_index)
        .all()
    )
    if not recs:
        return
    rows = [json.loads(r.data_json) for r in recs]
    confs = [json.loads(r.confidence_json or "{}") for r in recs]
    validated = validate_document_records(rows, confs)
    for rec, (norm, issues, _low) in zip(recs, validated, strict=False):
        rec.data_json = json.dumps(norm)
        rec.validation_json = json.dumps(issues)


@router.post("/uploads")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty file")
    stored, _path = save_upload_file(raw, file.filename or "upload.bin")
    doc = Document(
        stored_filename=stored,
        original_filename=file.filename or "upload.bin",
        content_type=file.content_type or "application/octet-stream",
        status=DocumentStatus.pending.value,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    background_tasks.add_task(process_document, doc.id)
    return {"id": doc.id, "status": doc.status, "original_filename": doc.original_filename}


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(db: Session = Depends(get_db)):
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    out: list[DocumentSummary] = []
    for d in docs:
        recs = db.query(OperationalRecord).filter(OperationalRecord.document_id == d.id).all()
        issue_count = 0
        review_count = 0
        for r in recs:
            val = json.loads(r.validation_json or "[]")
            if val:
                issue_count += 1
            conf = json.loads(r.confidence_json or "{}")
            low = any(float(v) < CONF_THRESHOLD for v in conf.values()) if conf else False
            err = any(x.get("severity") == "error" for x in val)
            if err or low:
                review_count += 1
        out.append(
            DocumentSummary(
                id=d.id,
                original_filename=d.original_filename,
                status=d.status,
                created_at=_iso(d.created_at) or "",
                processed_at=_iso(d.processed_at),
                record_count=len(recs),
                validation_issue_count=issue_count,
                needs_review_count=review_count,
            )
        )
    return out


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: int, db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(404, "Document not found")
    recs = (
        db.query(OperationalRecord)
        .filter(OperationalRecord.document_id == d.id)
        .order_by(OperationalRecord.row_index)
        .all()
    )
    return DocumentDetail(
        id=d.id,
        original_filename=d.original_filename,
        status=d.status,
        error_message=d.error_message,
        created_at=_iso(d.created_at) or "",
        processed_at=_iso(d.processed_at),
        records=[_record_out(r) for r in recs],
    )


@router.get("/documents/{document_id}/file")
def download_original(document_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse

    from app.config import get_settings

    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(404, "Document not found")
    path = get_settings().upload_dir / d.stored_filename
    if not path.is_file():
        raise HTTPException(404, "File not found on disk")
    return FileResponse(path, filename=d.original_filename, media_type=d.content_type)


@router.post("/documents/{document_id}/review")
def save_review(document_id: int, body: SaveReviewBody, db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(404, "Document not found")
    by_id = {r.id: r for r in db.query(OperationalRecord).filter(OperationalRecord.document_id == document_id)}
    now = datetime.utcnow()
    for item in body.records:
        rec = by_id.get(item.id)
        if not rec:
            continue
        rec.data_json = json.dumps(item.data)
        rec.is_reviewed = True
        rec.reviewed_at = now
    _revalidate_document(db, document_id)
    db.commit()
    return {"ok": True}


@router.post("/documents/{document_id}/revalidate")
def revalidate(document_id: int, db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(404, "Document not found")
    _revalidate_document(db, document_id)
    db.commit()
    recs = (
        db.query(OperationalRecord)
        .filter(OperationalRecord.document_id == document_id)
        .order_by(OperationalRecord.row_index)
        .all()
    )
    return {"records": [_record_out(r) for r in recs]}


@router.get("/records/search", response_model=list[RecordOut])
def search_records(
    db: Session = Depends(get_db),
    q: str | None = None,
    machine_no: str | None = None,
    employee_no: str | None = None,
    work_order_no: str | None = None,
    document_id: int | None = None,
    limit: int = Query(50, le=200),
):
    query = db.query(OperationalRecord).join(Document).filter(Document.status == DocumentStatus.ready.value)
    if document_id is not None:
        query = query.filter(OperationalRecord.document_id == document_id)
    if machine_no:
        query = query.filter(OperationalRecord.data_json.contains(machine_no))
    if employee_no:
        query = query.filter(OperationalRecord.data_json.contains(employee_no))
    if work_order_no:
        query = query.filter(OperationalRecord.data_json.contains(work_order_no))
    if q:
        pattern = f"%{q}%"
        query = query.filter(
            or_(
                OperationalRecord.data_json.ilike(pattern),
                Document.original_filename.ilike(pattern),
            )
        )
    recs = query.order_by(OperationalRecord.id.desc()).limit(limit).all()
    return [_record_out(r) for r in recs]


@router.get("/dashboard", response_model=DashboardStats)
def dashboard(db: Session = Depends(get_db)):
    total_uploads = db.query(func.count(Document.id)).scalar() or 0
    ready = db.query(func.count(Document.id)).filter(Document.status == DocumentStatus.ready.value).scalar() or 0
    failed = db.query(func.count(Document.id)).filter(Document.status == DocumentStatus.failed.value).scalar() or 0

    recs = (
        db.query(OperationalRecord)
        .join(Document)
        .filter(Document.status == DocumentStatus.ready.value)
        .all()
    )

    total_records = len(recs)
    val_fail = 0
    needs_review = 0
    shift_qty: dict[str, int] = {}
    machine_count: dict[str, int] = {}
    total_qty = 0
    total_hours = 0.0

    for r in recs:
        data = json.loads(r.data_json)
        val = json.loads(r.validation_json or "[]")
        conf = json.loads(r.confidence_json or "{}")
        if val:
            val_fail += 1
        low = any(float(v) < CONF_THRESHOLD for v in conf.values()) if conf else False
        if val or low:
            needs_review += 1

        sh = str(data.get("shift") or "Unknown")
        qty = data.get("quantity_produced")
        try:
            qv = int(qty) if qty is not None and str(qty).strip() != "" else 0
        except (TypeError, ValueError):
            qv = 0
        total_qty += qv
        shift_qty[sh] = shift_qty.get(sh, 0) + qv

        m = str(data.get("machine_no") or "Unknown")
        machine_count[m] = machine_count.get(m, 0) + 1

        try:
            total_hours += float(data.get("time_taken_hours") or 0)
        except (TypeError, ValueError):
            pass

    shift_keys = sorted({str(json.loads(r.data_json).get("shift") or "Unknown") for r in recs})
    shift_summary = []
    for k in shift_keys:
        cnt = sum(1 for r in recs if str(json.loads(r.data_json).get("shift") or "Unknown") == k)
        shift_summary.append({"shift": k, "records": cnt})

    qty_by_shift = [{"shift": k, "total_quantity": v} for k, v in sorted(shift_qty.items(), key=lambda x: x[0])]
    top_machines = sorted(
        [{"machine_no": k, "entries": v} for k, v in machine_count.items()],
        key=lambda x: x["entries"],
        reverse=True,
    )[:10]

    return DashboardStats(
        total_uploads=int(total_uploads),
        ready_documents=int(ready),
        failed_documents=int(failed),
        total_records=total_records,
        records_with_validation_failures=val_fail,
        records_needing_review=needs_review,
        shift_summary=shift_summary,
        quantity_by_shift=qty_by_shift,
        top_machines=top_machines,
        total_quantity_produced=total_qty,
        total_hours=round(total_hours, 2),
    )
