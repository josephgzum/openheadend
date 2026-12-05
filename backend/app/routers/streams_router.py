"""Live streams telemetry, CORS-safe MPEG-TS browser proxy, and Master M3U playlist."""

from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Multiplex, User
from app.services.playlist import build_master_m3u
from app.services.telemetry import telemetry_manager

router = APIRouter(tags=["streams"])


@router.get("/api/streams/telemetry")
async def get_telemetry_snapshot(_user: User = Depends(get_current_user)) -> dict:
    snap = telemetry_manager.get_latest_snapshot()
    if not snap:
        snap = await telemetry_manager.collect_once()
    return snap


@router.get("/api/streams/proxy/{mux_id}/{sid}")
async def proxy_mpegts_stream(
    mux_id: int,
    sid: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Proxy MuMuDVB HTTP Unicast MPEG-TS stream so browser mpegts.js works without CORS issues."""
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux or not mux.unicast:
        raise HTTPException(status_code=404, detail="Stream HTTP no disponible para este múltiplex.")

    upstream_url = f"http://127.0.0.1:{mux.port_http}/bysid/{sid}"

    async def _stream_generator():
        timeout = httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("GET", upstream_url) as resp:
                if resp.status_code != 200:
                    return
                async for chunk in resp.aiter_bytes(chunk_size=188 * 128):
                    yield chunk

    return StreamingResponse(
        _stream_generator(),
        media_type="video/mp2t",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/playlist/master.m3u", response_class=PlainTextResponse)
def get_master_playlist(
    request: Request,
    mode: str = Query(default="http", pattern="^(http|udp)$"),
    online: bool = Query(default=False),
    ip: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Master consolidated M3U playlist ready for XUI, Xtream UI, Flussonic, or VLC."""
    host_ip = ip
    if not host_ip:
        req_host = request.headers.get("host", "").split(":")[0].strip()
        if req_host and req_host not in ("localhost", "127.0.0.1"):
            host_ip = req_host

    m3u_text = build_master_m3u(db=db, host_ip=host_ip, mode=mode, only_online=online)
    return PlainTextResponse(
        content=m3u_text,
        media_type="audio/x-mpegurl; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="openheadend_master.m3u"'},
    )
