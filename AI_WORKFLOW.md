# AI Workflow — BiztelAI Assignment Prototype

This document describes how AI tools were used to build this prototype quickly and reliably.

## Tools used
| Tool | Role |
|------|------|
| **Cursor (Claude)** | Primary IDE agent: scaffolded FastAPI app, Gemini integration, validation rules, UI, docs |
| **Google Gemini API** | Runtime OCR + structured extraction from handwritten log images |
| **PyMuPDF** | PDF → PNG conversion for vision input |

## Development workflow

### 1. Requirements → structure
The assignment PDF was parsed into concrete deliverables: upload, extraction, review, confidence, validation, dashboard, search. The agent chose a **minimal vertical slice**:
- FastAPI + SQLite (no Docker/Postgres overhead for 48h deadline)
- Single-page vanilla JS UI (no React build step)
- `google-genai` SDK with JSON response mode

### 2. Extraction prompting
A single system prompt in `app/services/gemini_service.py` defines:
- Column schema aligned with sample “Machine shop data” sheets
- Rules for crossed-out corrections, Roman vs numeric shifts, dashed quantities
- Required JSON shape including per-field `field_confidence`

Temperature is kept low (`0.1`) and `response_mime_type=application/json` to reduce parsing failures.

### 3. Validation (deterministic layer)
Gemini output is **never trusted blindly**. `app/services/validation.py` applies regex and business rules (employee/machine formats, duplicate work orders within a document, empty qty, shift normalization). This mirrors how production systems separate **probabilistic extraction** from **hard constraints**.

### 4. Iteration / debugging
- **Import errors**: verified `google-genai` `GenerateContentConfig` fields in a venv before coding.
- **PowerShell**: used `;` instead of `&&` for Windows shell compatibility.
- **Empty model responses**: wrapped JSON parse with explicit error messages for easier demo debugging.

## Where AI helped most
- **Boilerplate speed** — models, routers, SQLAlchemy, static UI in one session
- **Prompt design** — encoding manufacturing field conventions from sample images
- **Validation catalog** — translating assignment examples into concrete rule codes
- **Documentation** — README, architecture notes, this file

## Where manual intervention was needed
- **API key / `.env`** — must be supplied locally (never committed)
- **Real extraction quality** — depends on photo quality; reviewers correct in UI
- **Deployment persistence** — hosted demos need volume for SQLite/uploads
- **Demo video** — human recording of product walkthrough (required submission)

## Suggested prompts for future work
- “Add Celery worker for extraction queue”
- “Export reviewed records to CSV”
- “Add duplicate work order detection across all uploads, not just one document”
- “Fine-tune confidence threshold per field type”

## Runtime AI vs build-time AI
| Phase | AI |
|-------|-----|
| **Build** | Cursor agent wrote most of the codebase |
| **Run** | Gemini reads each uploaded image/PDF and returns structured rows |

This matches an **AI-native** product pattern: LLM for messy perception, code for rules and workflow.
