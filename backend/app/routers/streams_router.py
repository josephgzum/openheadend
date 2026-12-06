"""Live streams telemetry, failover HTTP Play, channel M3U customization, and Master M3U."""

import json
import secrets
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import Channel, Multiplex, User
from app.schemas import (
    ChannelMetadataOut,
    ChannelMetadataUpdateRequest,
    HttpPlaySecuritySettings,
)
from app.services.dvb_hardware import get_primary_server_ip
from app.services.failover import failover_tracker, resolve_backup_urls, stream_with_failover
from app.services.http_play_security import (
    get_http_play_security,
    save_http_play_security,
    verify_http_play_access,
)
from app.services.playlist import build_master_m3u
from app.services.sessions import wrap_stream_with_session
from app.services.stream_analyzer import analyze_channel_stream
from app.services.telemetry import telemetry_manager

router = APIRouter(tags=["streams"])


def _is_primary_healthy(multiplex_id: int, sid: int, cc_threshold: int = 50) -> bool:
    snap = telemetry_manager.get_latest_snapshot()
    if not snap:
        return True
    for st in snap.get("streams", []):
        if st.get("multiplex_id") == multiplex_id and st.get("sid") == sid:
            if st.get("status") != "ON_AIR":
                return False
            if int(st.get("cc_errors", 0)) >= cc_threshold:
                return False
            return True
    return True


@router.get("/api/streams/telemetry")
async def get_telemetry_snapshot(_user: User = Depends(get_current_user)) -> dict:
    snap = telemetry_manager.get_latest_snapshot()
    if not snap:
        snap = await telemetry_manager.collect_once()
    return snap


@router.get("/api/streams/analyze/{mux_id}/{sid}")
async def analyze_stream_endpoint(
    mux_id: int,
    sid: int,
    probe: bool = Query(default=False),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Astra-style live stream & PID analyzer with optional ffprobe deep inspection."""
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")
    if not mux.unicast:
        raise HTTPException(
            status_code=400,
            detail="El analizador requiere HTTP Unicast habilitado en este múltiplex.",
        )
    result = await analyze_channel_stream(
        port_http=mux.port_http,
        delivery_system=mux.delivery_system,
        sid=sid,
        run_probe=probe,
    )
    result["multiplex_id"] = mux.id
    result["multiplex_name"] = mux.name
    result["instance_name"] = mux.instance_name
    result["adapter_num"] = mux.card
    result["delivery_system"] = mux.delivery_system
    result["freq"] = mux.freq
    return result


@router.get("/api/streams/play/{channel_id}")
async def play_channel_with_failover(
    channel_id: int,
    request: Request,
    key: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Protected HTTP Play endpoint with automatic Multi-Source failover & live session tracking."""
    sec = verify_http_play_access(
        request, db, key_param=key, token_param=token, enforce_connection_limit=True
    )

    ch = db.query(Channel).filter(Channel.id == channel_id).first()
    if not ch or not ch.enabled:
        raise HTTPException(status_code=404, detail="Canal no encontrado o deshabilitado.")

    mux = ch.multiplex
    primary_url = f"http://127.0.0.1:{mux.port_http}/bysid/{ch.sid}" if (mux and mux.unicast) else ""
    b_urls = resolve_backup_urls(getattr(ch, "backup_urls", "[]"), ch.backup_url or "")
    has_backup = bool(ch.failover_enabled and b_urls)
    if not primary_url and not has_backup:
        raise HTTPException(status_code=404, detail="Este canal no tiene salida HTTP ni respaldo configurado.")

    cc_limit = getattr(ch, "failover_cc_threshold", 50) or 50
    return_delay = getattr(ch, "failover_return_delay", 30) or 30
    on_demand_enabled = bool(mux and getattr(mux, "on_demand", False))
    healthy_hint = True if on_demand_enabled else (_is_primary_healthy(mux.id, ch.sid, cc_limit) if mux else False)

    base_gen = stream_with_failover(
        primary_url=primary_url,
        backup_url=ch.backup_url or "",
        backup_urls=b_urls,
        failover_enabled=bool(ch.failover_enabled),
        channel_id=ch.id,
        primary_healthy_hint=healthy_hint,
        primary_health_check=(lambda: _is_primary_healthy(mux.id, ch.sid, cc_limit)) if mux else None,
        return_delay_sec=return_delay,
        on_demand_instance=mux.instance_name if mux else None,
        on_demand_port=mux.port_http if mux else 4240,
        on_demand_enabled=on_demand_enabled,
        on_demand_idle_seconds=(getattr(mux, "on_demand_idle_seconds", 60) or 60) if mux else 60,
    )
    tracked_gen = wrap_stream_with_session(
        source_gen=base_gen,
        client_ip=request.client.host if request.client else "127.0.0.1",
        username=getattr(request.state, "iptv_user", "anonymous"),
        channel_name=ch.custom_name or ch.name,
        stream_type="dvb",
        target_id=ch.id,
        user_agent=request.headers.get("user-agent", ""),
        webhook_url=sec.session_webhook_url,
    )

    return StreamingResponse(
        tracked_gen,
        media_type="video/mp2t",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/streams/proxy/{mux_id}/{sid}")
async def proxy_mpegts_stream(
    mux_id: int,
    sid: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """CORS-safe MPEG-TS proxy for the integrated browser player (also honors channel failover)."""
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")

    ch = db.query(Channel).filter(Channel.multiplex_id == mux_id, Channel.sid == sid).first()
    primary_url = f"http://127.0.0.1:{mux.port_http}/bysid/{sid}" if mux.unicast else ""
    failover_enabled = bool(ch and ch.failover_enabled)
    backup_url = (ch.backup_url or "") if ch else ""
    b_urls = resolve_backup_urls(getattr(ch, "backup_urls", "[]"), backup_url) if ch else []

    if not primary_url and not (failover_enabled and b_urls):
        raise HTTPException(status_code=404, detail="Stream HTTP no disponible para este múltiplex.")

    cc_limit = (getattr(ch, "failover_cc_threshold", 50) or 50) if ch else 50
    return_delay = (getattr(ch, "failover_return_delay", 30) or 30) if ch else 30
    on_demand_enabled = bool(getattr(mux, "on_demand", False))

    return StreamingResponse(
        stream_with_failover(
            primary_url=primary_url,
            backup_url=backup_url,
            backup_urls=b_urls,
            failover_enabled=failover_enabled,
            channel_id=ch.id if ch else None,
            primary_healthy_hint=True if on_demand_enabled else _is_primary_healthy(mux_id, sid, cc_limit),
            primary_health_check=lambda: _is_primary_healthy(mux_id, sid, cc_limit),
            return_delay_sec=return_delay,
            on_demand_instance=mux.instance_name,
            on_demand_port=mux.port_http,
            on_demand_enabled=on_demand_enabled,
            on_demand_idle_seconds=getattr(mux, "on_demand_idle_seconds", 60) or 60,
        ),
        media_type="video/mp2t",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/playlist/master.m3u", response_class=PlainTextResponse)
def get_master_playlist(
    request: Request,
    mode: str = Query(default="play", pattern="^(play|http|udp|hls)$"),
    online: bool = Query(default=False),
    ip: Optional[str] = Query(default=None),
    key: Optional[str] = Query(default=None),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Master consolidated M3U playlist ready for XUI, Xtream UI, Flussonic, or VLC."""
    verify_http_play_access(request, db, key_param=key, token_param=token)

    host_header = request.headers.get("host", "").strip()
    host_ip = ip
    panel_port = settings.PORT
    if host_header:
        parts = host_header.split(":")
        req_host = parts[0].strip()
        if not host_ip and req_host and req_host not in ("localhost", "127.0.0.1"):
            host_ip = req_host
        if len(parts) > 1 and parts[1].isdigit():
            panel_port = int(parts[1])

    m3u_text = build_master_m3u(
        db=db,
        host_ip=host_ip,
        panel_port=panel_port,
        mode=mode,
        only_online=online,
        client_user=request.query_params.get("user") or request.query_params.get("username"),
        client_pass=request.query_params.get("pass") or request.query_params.get("password"),
    )
    return PlainTextResponse(
        content=m3u_text,
        media_type="audio/x-mpegurl; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="openheadend_master.m3u"'},
    )


# --- Channel M3U Customization & Failover Configuration ---

@router.get("/api/channels", response_model=List[ChannelMetadataOut])
def list_channels_metadata(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ChannelMetadataOut]:
    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_suffix = f"?key={sec.token}" if (sec.token_enabled and sec.token) else ""

    rows = (
        db.query(Channel)
        .join(Multiplex, Channel.multiplex_id == Multiplex.id)
        .order_by(Channel.sort_order.asc(), Multiplex.card.asc(), Channel.sid.asc())
        .all()
    )
    out: List[ChannelMetadataOut] = []
    for ch in rows:
        mux = ch.multiplex
        out.append(
            ChannelMetadataOut(
                id=ch.id,
                multiplex_id=mux.id,
                multiplex_name=mux.name,
                instance_name=mux.instance_name,
                adapter_num=mux.card,
                sid=ch.sid,
                number=ch.number,
                lcn=ch.lcn,
                name=ch.name,
                custom_name=ch.custom_name or "",
                group_title=ch.group_title or "",
                tvg_logo=ch.tvg_logo or "",
                sort_order=ch.sort_order or 0,
                enabled=bool(ch.enabled),
                failover_enabled=bool(ch.failover_enabled),
                backup_url=ch.backup_url or "",
                backup_urls=resolve_backup_urls(getattr(ch, "backup_urls", "[]"), ch.backup_url or ""),
                failover_return_delay=getattr(ch, "failover_return_delay", 30) or 30,
                failover_cc_threshold=getattr(ch, "failover_cc_threshold", 50) or 50,
                active_source=failover_tracker.get_source(ch.id),
                http_url=f"http://{server_ip}:{mux.port_http}/bysid/{ch.sid}" if mux.unicast else "",
                play_url=f"http://{server_ip}:{settings.PORT}/api/streams/play/{ch.id}{key_suffix}",
            )
        )
    return out


@router.put("/api/channels/{channel_id}", response_model=ChannelMetadataOut)
def update_channel_metadata(
    channel_id: int,
    payload: ChannelMetadataUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChannelMetadataOut:
    ch = db.query(Channel).filter(Channel.id == channel_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Canal no encontrado.")

    if payload.custom_name is not None:
        ch.custom_name = payload.custom_name.strip()
    if payload.group_title is not None:
        ch.group_title = payload.group_title.strip()
    if payload.tvg_logo is not None:
        ch.tvg_logo = payload.tvg_logo.strip()
    if payload.sort_order is not None:
        ch.sort_order = payload.sort_order
    if payload.enabled is not None:
        ch.enabled = payload.enabled
    if payload.failover_enabled is not None:
        ch.failover_enabled = payload.failover_enabled
    if payload.backup_url is not None:
        burl = payload.backup_url.strip()
        if burl and not burl.lower().startswith(("http://", "https://", "udp://", "srt://", "rtsp://")):
            raise HTTPException(
                status_code=400,
                detail="La URL de respaldo debe comenzar con http://, https://, udp://, srt:// o rtsp://",
            )
        ch.backup_url = burl
    if payload.backup_urls is not None:
        cleaned_urls: List[str] = []
        for raw_u in payload.backup_urls:
            u = str(raw_u or "").strip()
            if not u:
                continue
            if not u.lower().startswith(("http://", "https://", "udp://", "srt://", "rtsp://")):
                raise HTTPException(
                    status_code=400,
                    detail=f"URL de respaldo inválida: {u}",
                )
            if u not in cleaned_urls:
                cleaned_urls.append(u)
        ch.backup_urls = json.dumps(cleaned_urls)
        ch.backup_url = cleaned_urls[0] if cleaned_urls else ""
    if payload.failover_return_delay is not None:
        ch.failover_return_delay = payload.failover_return_delay
    if payload.failover_cc_threshold is not None:
        ch.failover_cc_threshold = payload.failover_cc_threshold

    db.commit()
    db.refresh(ch)
    mux = ch.multiplex
    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_suffix = f"?key={sec.token}" if (sec.token_enabled and sec.token) else ""
    return ChannelMetadataOut(
        id=ch.id,
        multiplex_id=mux.id,
        multiplex_name=mux.name,
        instance_name=mux.instance_name,
        adapter_num=mux.card,
        sid=ch.sid,
        number=ch.number,
        lcn=ch.lcn,
        name=ch.name,
        custom_name=ch.custom_name or "",
        group_title=ch.group_title or "",
        tvg_logo=ch.tvg_logo or "",
        sort_order=ch.sort_order or 0,
        enabled=bool(ch.enabled),
        failover_enabled=bool(ch.failover_enabled),
        backup_url=ch.backup_url or "",
        backup_urls=resolve_backup_urls(getattr(ch, "backup_urls", "[]"), ch.backup_url or ""),
        failover_return_delay=getattr(ch, "failover_return_delay", 30) or 30,
        failover_cc_threshold=getattr(ch, "failover_cc_threshold", 50) or 50,
        active_source=failover_tracker.get_source(ch.id),
        http_url=f"http://{server_ip}:{mux.port_http}/bysid/{ch.sid}" if mux.unicast else "",
        play_url=f"http://{server_ip}:{settings.PORT}/api/streams/play/{ch.id}{key_suffix}",
    )


# --- HTTP Play Security Settings ---

@router.get("/api/settings/http-play", response_model=HttpPlaySecuritySettings)
def get_http_play_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HttpPlaySecuritySettings:
    return get_http_play_security(db)


@router.put("/api/settings/http-play", response_model=HttpPlaySecuritySettings)
def update_http_play_settings(
    payload: HttpPlaySecuritySettings,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HttpPlaySecuritySettings:
    try:
        return save_http_play_security(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/settings/http-play/regenerate-token", response_model=HttpPlaySecuritySettings)
def regenerate_http_play_token(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HttpPlaySecuritySettings:
    current = get_http_play_security(db)
    current.token = secrets.token_urlsafe(24)
    return save_http_play_security(db, current)
