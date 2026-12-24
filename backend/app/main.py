from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers.api import router as api_router
from app.routers.profile_api import router as profile_router
from app.routers.voice_api import router as voice_router
from app.routers.prescription_scanner_api import router as scanner_router
from app.routers.lab_report_api import router as lab_router
from app.routers.clinical_intelligence_api import router as clinical_router
from app.routers.smart_care_api import router as smart_care_router
from app.routers.medical_records_api import router as medical_records_router
from app.routers.assistant_actions_api import router as assistant_actions_router
from app.routers.nutrition_api import router as nutrition_router
from app.routers.smartwatch_api import router as smartwatch_router

ROOT_DIR = Path(__file__).resolve().parents[2]
_logger = logging.getLogger("subrosa.startup")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        from app.services.rag import sync_rag_with_sqlite

        sync_rag_with_sqlite()
    except Exception as exc:
        _logger.warning("RAG startup sync skipped: %s", exc)
    yield


app = FastAPI(
    title="SUB ROSA Healthcare Innovation API",
    version="0.4.0",
    description="Unified Master Patient Profile, Clinical Review, rPPG, Qdrant RAG, and Local Ollama AI backend.",
    lifespan=lifespan,
)

allowed_origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_dev_static_cache(request: Request, call_next):
    response = await call_next(request)
    if settings.app_env != "production" and not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response

app.include_router(api_router)
app.include_router(profile_router)
app.include_router(voice_router)
app.include_router(scanner_router)
app.include_router(lab_router)
app.include_router(clinical_router)
app.include_router(smart_care_router)
app.include_router(medical_records_router)
app.include_router(assistant_actions_router)
app.include_router(nutrition_router)
app.include_router(smartwatch_router)

if (ROOT_DIR / "src").exists():
    app.mount("/src", StaticFiles(directory=str(ROOT_DIR / "src")), name="src")
if (ROOT_DIR / "public").exists():
    app.mount("/public", StaticFiles(directory=str(ROOT_DIR / "public")), name="public")


@app.get("/manifest.webmanifest")
def serve_manifest() -> FileResponse:
    return FileResponse(
        str(ROOT_DIR / "public" / "manifest.webmanifest"),
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def serve_service_worker() -> FileResponse:
    return FileResponse(
        str(ROOT_DIR / "sw.js"),
        media_type="application/javascript",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(ROOT_DIR / "index.html"))
