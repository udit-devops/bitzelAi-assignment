from __future__ import annotations

import json
import logging
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import Document, DocumentStatus, OperationalRecord
from app.services.gemini_service import extract_with_gemini
from app.services.validation import validate_document_records

logger = logging.getLogger(__name__)


def _safe_name(name: str) -> str:
    base = Path(name).name
    return f"{uuid.uuid4().hex}_{base}"


def save_upload_file(content: bytes, original_filename: str) -> tuple[str, Path]:
    settings = get_settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    stored = _safe_name(original_filename)
    path = settings.upload_dir / stored
    path.write_bytes(content)
    return stored, path


def process_document(document_id: int) -> None:
    db = SessionLocal()
    try:
        _process_document_session(db, document_id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("process_document failed for %s", document_id)
        try:
            doc = db.get(Document, document_id)
            if doc:
                doc.status = DocumentStatus.failed.value
                doc.error_message = traceback.format_exc()[:4000]
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def _process_document_session(db: Session, document_id: int) -> None:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    doc = db.get(Document, document_id)
    if not doc:
        return

    doc.status = DocumentStatus.processing.value
    db.flush()

    path = settings.upload_dir / doc.stored_filename
    if not path.is_file():
        raise FileNotFoundError("Uploaded file missing on disk")

    extracted = extract_with_gemini(
        settings.gemini_api_key,
        settings.gemini_model,
        path,
        doc.content_type,
    )
    rows = extracted["rows"]
    confidences = extracted["confidences"]
    notes_list: list = list(extracted.get("notes") or [])

    validated = validate_document_records(rows, confidences)

    if len(notes_list) < len(validated):
        notes_list.extend([None] * (len(validated) - len(notes_list)))

    db.query(OperationalRecord).filter(OperationalRecord.document_id == doc.id).delete()
    for idx, (norm, issues, _low) in enumerate(validated):
        cobj = confidences[idx] if idx < len(confidences) else {}
        n = notes_list[idx] if idx < len(notes_list) else None
        rec = OperationalRecord(
            document_id=doc.id,
            row_index=idx,
            data_json=json.dumps(norm),
            confidence_json=json.dumps(cobj),
            validation_json=json.dumps(issues),
            extraction_notes=n if isinstance(n, str) else None,
        )
        db.add(rec)

    doc.status = DocumentStatus.ready.value
    doc.processed_at = datetime.utcnow()
    doc.error_message = None
