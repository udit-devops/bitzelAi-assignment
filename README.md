# BiztelAI — AI-Powered Workflow Automation (Prototype)

Digitize handwritten **Machine shop data** log sheets: upload images/PDFs, extract rows with **Google Gemini**, validate business rules, review/correct in the UI, and view operational analytics.

## Quick start

### Prerequisites
- Python 3.11+
- [Gemini API key](https://aistudio.google.com/apikey)

### Setup

```bash
cd biztelai
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows — or cp on Unix
# Set GEMINI_API_KEY in .env
```

### Run

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open **http://127.0.0.1:8000**

### Demo flow
1. **Upload** — drop a sample machine-shop image or PDF.
2. Wait for Gemini extraction (status polls automatically).
3. **Review** — edit cells; amber = low confidence / warnings; red = validation errors.
4. **Save reviewed records** — re-runs validation on corrected data.
5. **Dashboard** — uploads, validation counts, shift & machine summaries.
6. **History / Search** — reopen past documents and filter records.

## Architecture overview

```
Browser (static UI)
    │  REST
    ▼
FastAPI (app/main.py)
    ├── POST /api/uploads        → save file, queue extraction
    ├── GET  /api/documents      → upload history
    ├── GET  /api/documents/{id} → rows + confidence + validation
    ├── POST /api/documents/{id}/review → save corrections
    ├── GET  /api/dashboard      → aggregates
    └── GET  /api/records/search → filter history

Background task (same process)
    └── Gemini multimodal JSON extraction
        └── validation rules → SQLite

Storage
    ├── uploads/          (original files)
    └── biztelai.sqlite3  (documents + operational_records)
```

### Extraction schema (per row)
| Field | Notes |
|-------|--------|
| `serial_no` | Row number |
| `date` | As written (e.g. `18/4/26`, `23/4`) |
| `shift` | `I` / `II` / `III` or `1`–`3` |
| `employee_no` | `BT####` |
| `operation_code` | 6 digits |
| `machine_no` | `MC-###` |
| `work_order_no` | Numeric |
| `quantity_produced` | Integer; `-` → null |
| `time_taken_hours` | Decimal hours |

Each field includes a **confidence score** (0–1) from the model. Fields below **0.75** are flagged in the UI.

### Validation rules (examples)
- Missing mandatory fields
- Empty quantity (`-` or blank)
- Invalid shift (must normalize to I/II/III)
- Employee format `^BT\d{4}$`
- Operation code length (6 digits)
- Machine format `^MC-\d{3}$`
- Suspicious time (>12h warning, >24h error)
- Duplicate work order numbers within the same upload

## Assumptions & tradeoffs
- **Single-process background tasks** — simple for a prototype; use Celery/Redis for production scale.
- **SQLite** — zero-config persistence; swap `DATABASE_URL` for Postgres in production.
- **First PDF page only** — rendered to PNG via PyMuPDF for Gemini vision.
- **Gemini `gemini-2.5-flash`** — best free-tier vision results in testing; override with `GEMINI_MODEL` in `.env`. Retries on 429/503.
- **No auth** — prototype scope; add tenant auth before real deployment.
- **Roman vs numeric shifts** — both accepted; normalized to Roman in validation when possible.

## Deploy (free tier)
Works on [Render](https://render.com), [Railway](https://railway.app), or [Fly.io](https://fly.io):

```bash
# Example start command
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set `GEMINI_API_KEY` in the host environment. Use a persistent disk/volume for `uploads/` and `biztelai.sqlite3` if you need data to survive restarts.

## Project layout

```
app/
  main.py              FastAPI app + static UI mount
  config.py            Settings (.env)
  database.py          SQLAlchemy engine
  models.py            Document, OperationalRecord
  schemas.py           Pydantic API models
  routers/api.py       REST endpoints
  services/
    gemini_service.py  Vision extraction
    validation.py      Business rules
    document_tasks.py  Upload + processing pipeline
static/                Frontend (vanilla JS)
templates/index.html
```

## Sample dataset
Use the images from the assignment **BiztelAI_Assignment_Dataset** (machine shop log photos). Upload them via the UI to test end-to-end extraction and validation.

## License
Prototype for BiztelAI internship assignment.
