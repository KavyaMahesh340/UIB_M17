from pathlib import Path
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.models.schemas import HealthResponse
from app.routers.m17 import router as m17_router
from app.routers.m17_dfm import router as m17_dfm_router
from app.services.supabase_client import SupabaseService


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


def create_app() -> FastAPI:
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="M17 Manufacturing Domain Agents — OCR & Supabase Ingestion",
        version="0.1.0",
        description="2D CAD Blueprint ingestion, PyMuPDF/OpenCV preprocessing, EasyOCR scanning, and Supabase persistence.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(m17_router)
    app.include_router(m17_dfm_router)
    app.mount("/uploads", StaticFiles(directory=str(settings.upload_path)), name="uploads")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/api/health", response_model=HealthResponse, tags=["System"])
    @app.get("/health", response_model=HealthResponse, include_in_schema=False)
    async def health() -> HealthResponse:
        service = SupabaseService()
        sb = await run_in_threadpool(service.check_health)
        return HealthResponse(
            status="ok",
            ocr_engine=settings.ocr_engine,
            **sb,
        )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
