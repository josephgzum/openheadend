"""OpenHeadend FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import SessionLocal, init_db
from app.routers import (
    adapters_router,
    alerts_router,
    auth_router,
    backup_router,
    epg_router,
    logs_router,
    multiplexes_router,
    restream_router,
    scanner_router,
    sessions_router,
    softcam_router,
    streams_router,
    tls_router,
    ws_router,
)
from app.services.restream_manager import restream_manager
from app.services.telemetry import telemetry_manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    auto_restreams = []
    try:
        adapters_router.sync_adapters_with_hardware(db)
        multiplexes_router.sync_existing_multiplexes(db)
        from app.models import NetworkStream

        auto_restreams = [
            restream_router._model_to_dict(ns)
            for ns in db.query(NetworkStream)
            .filter(NetworkStream.enabled.is_(True), NetworkStream.on_demand.is_(False))
            .all()
        ]
    except Exception:
        pass
    finally:
        db.close()

    telemetry_manager.start()
    restream_manager.start_background_reaper()
    for ns_dict in auto_restreams:
        await restream_manager.start_stream(ns_dict)
    yield
    await restream_manager.shutdown_all()
    await telemetry_manager.stop()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Profesional DVB / ISDB-T / IPTV Headend Manager para MuMuDVB 2.1.0 (estilo Astra Cesbo).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API & WebSocket routers
app.include_router(auth_router.router)
app.include_router(adapters_router.router)
app.include_router(multiplexes_router.router)
app.include_router(scanner_router.router)
app.include_router(streams_router.router)
app.include_router(restream_router.router)
app.include_router(sessions_router.router)
app.include_router(alerts_router.router)
app.include_router(epg_router.router)
app.include_router(softcam_router.router)
app.include_router(tls_router.router)
app.include_router(backup_router.router)
app.include_router(logs_router.router)
app.include_router(ws_router.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.VERSION}


# Serve compiled React + Vite frontend bundle in production
_frontend_dist = Path(settings.FRONTEND_DIST_DIR)
if _frontend_dist.exists() and (_frontend_dist / "index.html").exists():
    assets_dir = _frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="Endpoint no encontrado.")
        candidate = _frontend_dist / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(
            str(_frontend_dist / "index.html"),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
