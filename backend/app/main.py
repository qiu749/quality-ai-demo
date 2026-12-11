"""质量 AI Demo FastAPI 入口。"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from contextlib import asynccontextmanager

from app.api.routes_auth import router as auth_router
from app.api.routes_agent import router as agent_router
from app.api.routes_quality import router as quality_router
from app.api.routes_meta import router as meta_router
from app.api.routes_predict import router as predict_router
from app.api.routes_evidence import router as evidence_router
from app.api.routes_samples import router as samples_router
from app.api.routes_conversations import router as conversations_router
from app.api.routes_schedules import router as schedules_router
from app.api.routes_risks import router as risks_router
from app.api.routes_knowledge import router as knowledge_router
from app.api.routes_memories import router as memories_router
from app.api.routes_skills import router as skills_router
from app.api.routes_ml import router as ml_router
from app.config import get_settings
from app.core.scheduler import start_scheduler, stop_scheduler

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.db.auth_store import ensure_bootstrap_admin
    from app.db.knowledge import seed_builtin_documents
    from app.core.agent.skills import sync_builtin_skills
    cfg = get_settings()
    if cfg.auth_enabled:
        ensure_bootstrap_admin()
    seed_builtin_documents()
    sync_builtin_skills()
    try:
        from app.core.knowledge.vectors import ensure_vector_index
        ensure_vector_index()
    except Exception:
        pass
    if cfg.run_scheduler:
        start_scheduler()
    try:
        yield
    finally:
        if cfg.run_scheduler:
            stop_scheduler()


app = FastAPI(
    title="质量 AI Demo",
    version=__version__,
    description="基于 MOM 的 AI 智能质量分析与风险预警助手（Quality AI Copilot）。拉力/推力预测作为可选专项保留。预测库独立，不写 MOM。",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_origin_regex=getattr(settings, "cors_origin_regex", None) or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api")
app.include_router(meta_router, prefix="/api")
app.include_router(samples_router, prefix="/api")
app.include_router(evidence_router, prefix="/api")
app.include_router(predict_router, prefix="/api")
app.include_router(agent_router, prefix="/api")
app.include_router(quality_router, prefix="/api")
app.include_router(conversations_router, prefix="/api")
app.include_router(schedules_router, prefix="/api")
app.include_router(risks_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(memories_router, prefix="/api")
app.include_router(skills_router, prefix="/api")
app.include_router(ml_router, prefix="/api")


def _api_root():
    return {
        "name": "质量 AI Demo",
        "version": __version__,
        "docs": "/docs",
        "data_source": settings.source_code,
        "data_source_label": settings.source_label,
    }


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_SPA_RESERVED = {"api", "docs", "redoc", "openapi.json"}


if FRONTEND_DIST.is_dir() and (FRONTEND_DIST / "index.html").is_file():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/")
    def spa_index():
        return FileResponse(FRONTEND_DIST / "index.html")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        first = full_path.split("/", 1)[0]
        if first in _SPA_RESERVED:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        try:
            candidate = (FRONTEND_DIST / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST.resolve()):
                return FileResponse(candidate)
        except (OSError, ValueError):
            pass
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    def root():
        return _api_root()
