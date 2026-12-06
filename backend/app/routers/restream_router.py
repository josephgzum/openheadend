"""IP Restream (HTTP, UDP, HLS, RTSP, SRT) and on-demand HLS (.m3u8) endpoints."""

import asyncio
import re
from pathlib import Path
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import Channel, Multiplex, NetworkStream, User
from app.schemas import (
    NetworkStreamCreateRequest,
    NetworkStreamOut,
    NetworkStreamUpdateRequest,
)
from app.services.dvb_hardware import get_primary_server_ip
from app.services.http_play_security import get_http_play_security, verify_http_play_access
from app.services.restream_manager import (
    build_ffmpeg_http_pipe_cmd,
    detect_ffmpeg_binary,
    restream_manager,
    slugify_stream_name,
)
from app.services.sessions import wrap_stream_with_session

router = APIRouter(tags=["restreams-hls"])
SAFE_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9_.-]+\.(?:m3u8|ts)$")


def _model_to_dict(ns: NetworkStream) -> Dict:
    return {
        "id": ns.id,
        "name": ns.name,
        "slug": ns.slug,
        "input_protocol": ns.input_protocol,
        "input_url": ns.input_url,
        "backup_input_url": ns.backup_input_url,
        "rtsp_transport": ns.rtsp_transport,
        "srt_latency_ms": ns.srt_latency_ms,
        "srt_passphrase": ns.srt_passphrase,
        "output_http_ts": ns.output_http_ts,
        "output_hls": ns.output_hls,
        "output_udp_enabled": ns.output_udp_enabled,
        "output_udp_url": ns.output_udp_url,
        "output_srt_enabled": ns.output_srt_enabled,
        "output_srt_url": ns.output_srt_url,
        "on_demand": ns.on_demand,
    }


def _serialize_stream(ns: NetworkStream, server_ip: str, key_suffix: str) -> NetworkStreamOut:
    st = restream_manager.get_status(ns.id)
    play_url = (
        f"http://{server_ip}:{settings.PORT}/api/restreams/play/{ns.id}{key_suffix}"
        if ns.output_http_ts
        else ""
    )
    hls_url = (
        f"http://{server_ip}:{settings.PORT}/api/restreams/hls/{ns.id}/index.m3u8{key_suffix}"
        if ns.output_hls
        else ""
    )
    return NetworkStreamOut(
        id=ns.id,
        slug=ns.slug,
        name=ns.name,
        group_title=ns.group_title or "IP Streams",
        tvg_logo=ns.tvg_logo or "",
        enabled=ns.enabled,
        input_protocol=ns.input_protocol,
        input_url=ns.input_url,
        backup_input_url=ns.backup_input_url or "",
        rtsp_transport=ns.rtsp_transport or "tcp",
        srt_latency_ms=ns.srt_latency_ms or 200,
        srt_passphrase=ns.srt_passphrase or "",
        output_http_ts=ns.output_http_ts,
        output_hls=ns.output_hls,
        output_udp_enabled=ns.output_udp_enabled,
        output_udp_url=ns.output_udp_url or "",
        output_srt_enabled=ns.output_srt_enabled,
        output_srt_url=ns.output_srt_url or "",
        include_in_m3u=ns.include_in_m3u,
        on_demand=ns.on_demand,
        status=st["status"],
        pid=st["pid"],
        bitrate_kbps=st["bitrate_kbps"],
        uptime_seconds=st["uptime_seconds"],
        restarts=st["restarts"],
        last_error=st["last_error"],
        play_url=play_url,
        hls_url=hls_url,
        created_at=ns.created_at,
        updated_at=ns.updated_at,
    )


@router.get("/api/restreams")
def list_restreams(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_suffix = f"?key={sec.token}" if (sec.token_enabled and sec.token) else ""
    rows = db.query(NetworkStream).order_by(NetworkStream.id.asc()).all()
    ffmpeg_bin = detect_ffmpeg_binary()
    return {
        "ffmpeg_installed": ffmpeg_bin is not None,
        "ffmpeg_path": ffmpeg_bin or "",
        "streams": [_serialize_stream(r, server_ip, key_suffix).model_dump() for r in rows],
    }


@router.post("/api/restreams", response_model=NetworkStreamOut, status_code=status.HTTP_201_CREATED)
async def create_restream(
    payload: NetworkStreamCreateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NetworkStreamOut:
    base_slug = slugify_stream_name(payload.name)
    slug = base_slug
    idx = 2
    while db.query(NetworkStream).filter(NetworkStream.slug == slug).first():
        slug = f"{base_slug}-{idx}"
        idx += 1

    ns = NetworkStream(
        name=payload.name.strip(),
        slug=slug,
        group_title=payload.group_title.strip() or "IP Streams",
        tvg_logo=payload.tvg_logo.strip(),
        enabled=payload.enabled,
        input_protocol=payload.input_protocol,
        input_url=payload.input_url.strip(),
        backup_input_url=payload.backup_input_url.strip(),
        rtsp_transport=payload.rtsp_transport,
        srt_latency_ms=payload.srt_latency_ms,
        srt_passphrase=payload.srt_passphrase,
        output_http_ts=payload.output_http_ts,
        output_hls=payload.output_hls,
        output_udp_enabled=payload.output_udp_enabled,
        output_udp_url=payload.output_udp_url.strip(),
        output_srt_enabled=payload.output_srt_enabled,
        output_srt_url=payload.output_srt_url.strip(),
        include_in_m3u=payload.include_in_m3u,
        on_demand=payload.on_demand,
    )
    db.add(ns)
    db.commit()
    db.refresh(ns)

    if payload.start_now and ns.enabled and not ns.on_demand:
        await restream_manager.start_stream(_model_to_dict(ns))

    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_suffix = f"?key={sec.token}" if (sec.token_enabled and sec.token) else ""
    return _serialize_stream(ns, server_ip, key_suffix)


@router.put("/api/restreams/{stream_id}", response_model=NetworkStreamOut)
async def update_restream(
    stream_id: int,
    payload: NetworkStreamUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NetworkStreamOut:
    ns = db.query(NetworkStream).filter(NetworkStream.id == stream_id).first()
    if not ns:
        raise HTTPException(status_code=404, detail="Entrada IP no encontrada.")

    ns.name = payload.name.strip()
    ns.group_title = payload.group_title.strip() or "IP Streams"
    ns.tvg_logo = payload.tvg_logo.strip()
    ns.enabled = payload.enabled
    ns.input_protocol = payload.input_protocol
    ns.input_url = payload.input_url.strip()
    ns.backup_input_url = payload.backup_input_url.strip()
    ns.rtsp_transport = payload.rtsp_transport
    ns.srt_latency_ms = payload.srt_latency_ms
    ns.srt_passphrase = payload.srt_passphrase
    ns.output_http_ts = payload.output_http_ts
    ns.output_hls = payload.output_hls
    ns.output_udp_enabled = payload.output_udp_enabled
    ns.output_udp_url = payload.output_udp_url.strip()
    ns.output_srt_enabled = payload.output_srt_enabled
    ns.output_srt_url = payload.output_srt_url.strip()
    ns.include_in_m3u = payload.include_in_m3u
    ns.on_demand = payload.on_demand
    db.commit()
    db.refresh(ns)

    if payload.restart_now:
        if ns.enabled and not ns.on_demand:
            await restream_manager.start_stream(_model_to_dict(ns))
        else:
            await restream_manager.stop_stream(ns.id)

    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_suffix = f"?key={sec.token}" if (sec.token_enabled and sec.token) else ""
    return _serialize_stream(ns, server_ip, key_suffix)


@router.delete("/api/restreams/{stream_id}")
async def delete_restream(
    stream_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ns = db.query(NetworkStream).filter(NetworkStream.id == stream_id).first()
    if not ns:
        raise HTTPException(status_code=404, detail="Entrada IP no encontrada.")
    await restream_manager.stop_stream(ns.id)
    name = ns.name
    db.delete(ns)
    db.commit()
    return {"ok": True, "message": f"Entrada IP '{name}' eliminada."}


@router.post("/api/restreams/{stream_id}/action")
async def control_restream(
    stream_id: int,
    action: str = Query(..., pattern="^(start|stop|restart)$"),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ns = db.query(NetworkStream).filter(NetworkStream.id == stream_id).first()
    if not ns:
        raise HTTPException(status_code=404, detail="Entrada IP no encontrada.")
    if action == "stop":
        await restream_manager.stop_stream(ns.id)
    else:
        await restream_manager.start_stream(_model_to_dict(ns))
    return {"ok": True, "status": restream_manager.get_status(ns.id)}


@router.get("/api/restreams/play/{stream_id}")
async def play_network_stream_http(
    stream_id: int,
    request: Request,
    key: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream any NetworkStream (HTTP/UDP/HLS/RTSP/SRT) as live HTTP MPEG-TS (-c copy)."""
    sec = verify_http_play_access(
        request, db, key_param=key, token_param=token, enforce_connection_limit=True
    )
    ns = db.query(NetworkStream).filter(NetworkStream.id == stream_id).first()
    if not ns or not ns.enabled or not ns.output_http_ts:
        raise HTTPException(status_code=404, detail="Stream HTTP no disponible.")

    ffmpeg_bin = detect_ffmpeg_binary()
    if not ffmpeg_bin:
        raise HTTPException(status_code=503, detail="ffmpeg no está instalado en el servidor.")

    stream_dict = _model_to_dict(ns)
    cmd = build_ffmpeg_http_pipe_cmd(stream_dict, ffmpeg_bin=ffmpeg_bin)

    async def _gen():
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            assert proc.stdout is not None
            while True:
                if await request.is_disconnected():
                    break
                chunk = await proc.stdout.read(188 * 128)
                if not chunk:
                    break
                yield chunk
        finally:
            if proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass

    tracked = wrap_stream_with_session(
        source_gen=_gen(),
        client_ip=request.client.host if request.client else "127.0.0.1",
        username=getattr(request.state, "iptv_user", "anonymous"),
        channel_name=ns.name,
        stream_type="restream",
        target_id=ns.id,
        user_agent=request.headers.get("user-agent", ""),
        webhook_url=sec.session_webhook_url,
    )

    return StreamingResponse(
        tracked,
        media_type="video/mp2t",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/restreams/hls/{stream_id}/{filename}")
async def serve_network_stream_hls(
    stream_id: int,
    filename: str,
    request: Request,
    key: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Serve live HLS (.m3u8 and .ts segments) for a NetworkStream."""
    if not SAFE_SEGMENT_RE.match(filename):
        raise HTTPException(status_code=400, detail="Archivo HLS inválido.")
    verify_http_play_access(request, db, key_param=key, token_param=token)

    ns = db.query(NetworkStream).filter(NetworkStream.id == stream_id).first()
    if not ns or not ns.enabled or not ns.output_hls:
        raise HTTPException(status_code=404, detail="Salida HLS no habilitada para este stream.")

    st = restream_manager.get_status(ns.id)
    if st["status"] == "OFFLINE":
        await restream_manager.start_stream(_model_to_dict(ns))
        hls_dir = restream_manager.get_hls_dir(ns.id)
        for _ in range(30):
            if (hls_dir / filename).exists():
                break
            await asyncio.sleep(0.2)

    file_path = restream_manager.get_hls_dir(ns.id) / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Segmento HLS aún generándose, reintente en 2s.")

    media_type = "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    return FileResponse(
        str(file_path),
        media_type=media_type,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@router.get("/api/hls/dvb/{channel_id}/{filename}")
async def serve_dvb_channel_hls(
    channel_id: int,
    filename: str,
    request: Request,
    key: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> FileResponse:
    """On-demand zero-CPU HLS (.m3u8) output for ANY DVB channel."""
    if not SAFE_SEGMENT_RE.match(filename):
        raise HTTPException(status_code=400, detail="Archivo HLS inválido.")
    verify_http_play_access(request, db, key_param=key, token_param=token)

    ch = db.query(Channel).filter(Channel.id == channel_id).first()
    if not ch or not ch.enabled:
        raise HTTPException(status_code=404, detail="Canal DVB no encontrado.")
    mux = db.query(Multiplex).filter(Multiplex.id == ch.multiplex_id).first()
    if not mux or not mux.unicast:
        raise HTTPException(status_code=404, detail="Canal DVB sin HTTP Unicast habilitado.")

    source_url = f"http://127.0.0.1:{mux.port_http}/bysid/{ch.sid}"
    try:
        hls_dir = await restream_manager.ensure_dvb_hls(ch.id, source_url)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    restream_manager.touch_dvb_hls(ch.id)
    file_path = hls_dir / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Playlist HLS aún generándose, reintente.")

    media_type = "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    return FileResponse(
        str(file_path),
        media_type=media_type,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )
