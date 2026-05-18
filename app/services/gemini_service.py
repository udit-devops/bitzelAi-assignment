from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

EXTRACTION_SYSTEM = """You are an expert OCR assistant for manufacturing "Machine shop data" log sheets.
Extract every handwritten DATA row from the table (ignore completely blank rows).
Rules:
- Prefer the final corrected value if text is crossed out and rewritten above it.
- Dates may be DD/MM/YY, DD/M/YY, or DD/M; keep the string as written but fix obvious OCR slips.
- Shift may be Roman numerals I, II, III or digits 1–3.
- Employee numbers look like BT####.
- Machine numbers look like MC-### (three digits) possibly written as Mc - ### — normalize mentally.
- Operation codes are 6 digits.
- Work order numbers are numeric (often 6+ digits).
- Quantity is an integer; a dash or blank means null.
- Time taken is decimal hours.

Respond with ONLY JSON (no markdown fences) in this exact shape:
{
  "rows": [
    {
      "serial_no": 1,
      "date": "18/4/26",
      "shift": "I",
      "employee_no": "BT1234",
      "operation_code": "543210",
      "machine_no": "MC-730",
      "work_order_no": "165455",
      "quantity_produced": 10,
      "time_taken_hours": 2.5,
      "field_confidence": {
        "date": 0.0,
        "shift": 0.0,
        "employee_no": 0.0,
        "operation_code": 0.0,
        "machine_no": 0.0,
        "work_order_no": 0.0,
        "quantity_produced": 0.0,
        "time_taken_hours": 0.0
      },
      "notes": "short optional note about ambiguity"
    }
  ]
}

field_confidence must be between 0 and 1 for each key. Lower confidence for crossed-out corrections, faint ink, or ambiguous digits.
If a numeric field is unreadable, use null and set confidence low for that field.
"""


def _strip_json_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def pdf_first_page_png(data: bytes, dpi: int = 150) -> tuple[bytes, str]:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        page = doc.load_page(0)
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes("png"), "image/png"
    finally:
        doc.close()


def load_document_bytes(path: Path, content_type: str) -> tuple[bytes, str]:
    raw = path.read_bytes()
    ct = (content_type or "").lower()
    if "pdf" in ct or path.suffix.lower() == ".pdf":
        try:
            return pdf_first_page_png(raw)
        except Exception:
            return raw, "application/pdf"
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }[path.suffix.lower()]
        return raw, mime
    return raw, "image/jpeg"


def extract_with_gemini(api_key: str, model: str, file_path: Path, content_type: str) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    data, mime = load_document_bytes(file_path, content_type)
    client = genai.Client(api_key=api_key)

    parts: list[Any] = [
        types.Part.from_bytes(data=data, mime_type=mime),
        types.Part.from_text(text=EXTRACTION_SYSTEM + "\nExtract from this document now."),
    ]

    last_err: Exception | None = None
    for attempt in range(4):
        try:
            response = client.models.generate_content(
                model=model,
                contents=parts,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
            break
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            if "429" in msg or "503" in msg or "RESOURCE_EXHAUSTED" in msg or "UNAVAILABLE" in msg:
                time.sleep(min(15, 2 ** attempt * 2))
                continue
            raise
    else:
        raise RuntimeError(f"Gemini API unavailable after retries: {last_err}") from last_err

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise RuntimeError("Gemini returned an empty response. Check API key, model name, and quota.")
    try:
        payload = json.loads(_strip_json_fence(raw_text))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Could not parse JSON from model: {e}") from e
    rows = payload.get("rows") or []
    normalized: list[dict[str, Any]] = []
    confidences: list[dict[str, float]] = []
    notes: list[str | None] = []

    keys = [
        "date",
        "shift",
        "employee_no",
        "operation_code",
        "machine_no",
        "work_order_no",
        "quantity_produced",
        "time_taken_hours",
    ]
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        r = {
            "serial_no": row.get("serial_no", i + 1),
            "date": row.get("date"),
            "shift": row.get("shift"),
            "employee_no": row.get("employee_no"),
            "operation_code": row.get("operation_code"),
            "machine_no": row.get("machine_no"),
            "work_order_no": row.get("work_order_no"),
            "quantity_produced": row.get("quantity_produced"),
            "time_taken_hours": row.get("time_taken_hours"),
        }
        fc = row.get("field_confidence") or {}
        conf = {k: float(fc.get(k, 0.8)) for k in keys}
        normalized.append(r)
        confidences.append(conf)
        notes.append(row.get("notes"))

    return {"rows": normalized, "confidences": confidences, "notes": notes, "raw_model_text": raw_text}
