"""Live client sessions monitor (with instant Kick) and IPTV client account management."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import IptvClientAccount, User
from app.schemas import (
    IptvClientCreateRequest,
    IptvClientOut,
    IptvClientUpdateRequest,
)
from app.services.dvb_hardware import get_primary_server_ip
from app.services.http_play_security import get_http_play_security, validate_ip_whitelist
from app.services.sessions import session_manager

router = APIRouter(tags=["sessions-clients"])


def _serialize_client(acct: IptvClientAccount, server_ip: str, key_param: str) -> IptvClientOut:
    allowed = [x.strip() for x in (acct.allowed_ips or "").replace("\n", ",").split(",") if x.strip()]
    extra_key = f"&key={key_param}" if key_param else ""
    m3u_url = f"http://{server_ip}:{settings.PORT}/api/playlist/master.m3u?mode=play&user={acct.username}&pass={acct.password}{extra_key}"
    return IptvClientOut(
        id=acct.id,
        username=acct.username,
        password=acct.password,
        enabled=bool(acct.enabled),
        max_connections=acct.max_connections,
        allowed_ips=allowed,
        expires_at=acct.expires_at,
        notes=acct.notes or "",
        active_connections=session_manager.count_user_sessions(acct.username),
        m3u_url=m3u_url,
        created_at=acct.created_at,
        updated_at=acct.updated_at,
    )


@router.get("/api/sessions")
def list_active_sessions(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sessions = session_manager.list_sessions()
    sec = get_http_play_security(db)
    return {
        "total": len(sessions),
        "total_mb_sent": round(sum(s["mb_sent"] for s in sessions), 2),
        "session_webhook_url": sec.session_webhook_url,
        "client_accounts_enabled": sec.client_accounts_enabled,
        "sessions": sessions,
    }


@router.delete("/api/sessions/{session_id}")
def kick_active_session(
    session_id: str,
    _user: User = Depends(get_current_user),
) -> dict:
    kicked = session_manager.kick_session(session_id)
    if not kicked:
        raise HTTPException(status_code=404, detail="Sesión no encontrada o ya finalizada.")
    return {"ok": True, "message": f"Sesión {session_id} desconectada (Kick)."}


@router.get("/api/iptv-clients", response_model=List[IptvClientOut])
def list_iptv_clients(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[IptvClientOut]:
    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_param = sec.token if (sec.token_enabled and sec.token) else ""
    rows = db.query(IptvClientAccount).order_by(IptvClientAccount.id.asc()).all()
    return [_serialize_client(r, server_ip, key_param) for r in rows]


@router.post("/api/iptv-clients", response_model=IptvClientOut, status_code=status.HTTP_201_CREATED)
def create_iptv_client(
    payload: IptvClientCreateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IptvClientOut:
    uname = payload.username.strip()
    if db.query(IptvClientAccount).filter(IptvClientAccount.username == uname).first():
        raise HTTPException(status_code=409, detail=f"La cuenta IPTV '{uname}' ya existe.")
    try:
        ips = validate_ip_whitelist(payload.allowed_ips)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    acct = IptvClientAccount(
        username=uname,
        password=payload.password.strip(),
        enabled=payload.enabled,
        max_connections=payload.max_connections,
        allowed_ips="\n".join(ips),
        expires_at=payload.expires_at,
        notes=payload.notes.strip(),
    )
    db.add(acct)
    db.commit()
    db.refresh(acct)

    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_param = sec.token if (sec.token_enabled and sec.token) else ""
    return _serialize_client(acct, server_ip, key_param)


@router.put("/api/iptv-clients/{client_id}", response_model=IptvClientOut)
def update_iptv_client(
    client_id: int,
    payload: IptvClientUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IptvClientOut:
    acct = db.query(IptvClientAccount).filter(IptvClientAccount.id == client_id).first()
    if not acct:
        raise HTTPException(status_code=404, detail="Cuenta IPTV no encontrada.")

    if payload.password is not None:
        acct.password = payload.password.strip()
    if payload.enabled is not None:
        acct.enabled = payload.enabled
    if payload.max_connections is not None:
        acct.max_connections = payload.max_connections
    if payload.allowed_ips is not None:
        try:
            ips = validate_ip_whitelist(payload.allowed_ips)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        acct.allowed_ips = "\n".join(ips)
    if payload.expires_at is not None:
        acct.expires_at = payload.expires_at
    if payload.notes is not None:
        acct.notes = payload.notes.strip()

    db.commit()
    db.refresh(acct)

    server_ip = get_primary_server_ip()
    sec = get_http_play_security(db)
    key_param = sec.token if (sec.token_enabled and sec.token) else ""
    return _serialize_client(acct, server_ip, key_param)


@router.delete("/api/iptv-clients/{client_id}")
def delete_iptv_client(
    client_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    acct = db.query(IptvClientAccount).filter(IptvClientAccount.id == client_id).first()
    if not acct:
        raise HTTPException(status_code=404, detail="Cuenta IPTV no encontrada.")
    uname = acct.username
    db.delete(acct)
    db.commit()
    return {"ok": True, "message": f"Cuenta IPTV '{uname}' eliminada."}
