import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from app.config import get_settings
from app.database import init_db
from app.routers import api

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("biztelai")

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="BiztelAI Workflow Automation", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api.router)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    
    # Resolves absolute path dynamically on Linux/Render containers
    upload_path = get_settings().upload_dir.resolve()
    upload_path.mkdir(parents=True, exist_ok=True)
    
    # Mounts safely right here
    app.mount("/uploads", StaticFiles(directory=str(upload_path)), name="uploads")
    
    logger.info(f"Database initialized. Uploads mapped to: {upload_path}")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})