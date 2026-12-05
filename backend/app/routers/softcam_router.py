"""Managed Softcam / OSCam CRUD, live ECM status, and service control endpoints."""

from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import SoftcamProfile, User
from app.schemas import (
    AdapterServiceActionRequest,
    SoftcamCreateRequest,
    SoftcamOut,
    SoftcamUpdateRequest,
)
from app.services.oscam_manager import (
    control_oscam_service,
    fetch_oscam_live_status,
    generate_constant_cw,
    generate_oscam_conf,
    generate_oscam_server,
    get_oscam_service_status,
    slugify_reader_label,
    sync_and_apply_oscam_configs,
)

router = APIRouter(prefix="/api/softcams", tags=["softcams"])


def _serialize_profile(p: SoftcamProfile, live_map: Dict[str, dict]) -> SoftcamOut:
    live = live_map.get(p.name, {})
    status_text = (
        live.get("status_text", "OFFLINE") if p.enabled else "DISABLED"
    )
    return SoftcamOut(
        id=p.id,
        name=p.name,
        display_name=p.display_name,
        protocol=p.protocol,
        enabled=p.enabled,
        host=p.host,
        port=p.port,
        username=p.username,
        password=p.password,
        des_key=p.des_key,
        caid=p.caid,
        ident=p.ident,
        group_num=p.group_num,
        fallback=p.fallback,
        reconnect_timeout=p.reconnect_timeout,
        constcw_entries=p.constcw_entries,
        notes=p.notes,
        connected=bool(live.get("connected", False)) if p.enabled else False,
        status_text=status_text,
        ecm_time_ms=live.get("ecm_time_ms"),
        ecm_ok=int(live.get("ecm_ok", 0)),
        ecm_nok=int(live.get("ecm_nok", 0)),
        current_caid=str(live.get("current_caid", "")),
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("")
async def list_softcams(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    profiles = db.query(SoftcamProfile).order_by(SoftcamProfile.id.asc()).all()
    svc = get_oscam_service_status()
    live_map = await fetch_oscam_live_status() if svc.get("status") == "active" else {}
    return {
        "service": svc,
        "profiles": [_serialize_profile(p, live_map).model_dump() for p in profiles],
    }


@router.post("", response_model=SoftcamOut, status_code=status.HTTP_201_CREATED)
async def create_softcam(
    payload: SoftcamCreateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SoftcamOut:
    base_slug = slugify_reader_label(payload.display_name)
    slug = base_slug
    idx = 2
    while db.query(SoftcamProfile).filter(SoftcamProfile.name == slug).first():
        slug = f"{base_slug}_{idx}"
        idx += 1

    profile = SoftcamProfile(
        name=slug,
        display_name=payload.display_name.strip(),
        protocol=payload.protocol,
        enabled=payload.enabled,
        host=payload.host.strip(),
        port=payload.port,
        username=payload.username.strip(),
        password=payload.password,
        des_key=payload.des_key.strip(),
        caid=payload.caid.strip(),
        ident=payload.ident.strip(),
        group_num=payload.group_num,
        fallback=payload.fallback,
        reconnect_timeout=payload.reconnect_timeout,
        constcw_entries=payload.constcw_entries,
        notes=payload.notes.strip(),
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    if payload.apply_now:
        sync_and_apply_oscam_configs(db, restart_service=True)

    live_map = await fetch_oscam_live_status()
    return _serialize_profile(profile, live_map)


@router.put("/{softcam_id}", response_model=SoftcamOut)
async def update_softcam(
    softcam_id: int,
    payload: SoftcamUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SoftcamOut:
    profile = db.query(SoftcamProfile).filter(SoftcamProfile.id == softcam_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Perfil Softcam no encontrado.")

    profile.display_name = payload.display_name.strip()
    profile.protocol = payload.protocol
    profile.enabled = payload.enabled
    profile.host = payload.host.strip()
    profile.port = payload.port
    profile.username = payload.username.strip()
    profile.password = payload.password
    profile.des_key = payload.des_key.strip()
    profile.caid = payload.caid.strip()
    profile.ident = payload.ident.strip()
    profile.group_num = payload.group_num
    profile.fallback = payload.fallback
    profile.reconnect_timeout = payload.reconnect_timeout
    profile.constcw_entries = payload.constcw_entries
    profile.notes = payload.notes.strip()

    db.commit()
    db.refresh(profile)

    if payload.apply_now:
        sync_and_apply_oscam_configs(db, restart_service=True)

    live_map = await fetch_oscam_live_status()
    return _serialize_profile(profile, live_map)


@router.delete("/{softcam_id}")
def delete_softcam(
    softcam_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    profile = db.query(SoftcamProfile).filter(SoftcamProfile.id == softcam_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Perfil Softcam no encontrado.")
    name = profile.display_name
    db.delete(profile)
    db.commit()
    sync_and_apply_oscam_configs(db, restart_service=True)
    return {"ok": True, "message": f"Perfil Softcam '{name}' eliminado."}


@router.post("/service")
def control_oscam(
    payload: AdapterServiceActionRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.action in ("start", "restart"):
        sync_and_apply_oscam_configs(db, restart_service=False)
    ok, msg = control_oscam_service(payload.action)
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    return {"ok": True, "message": msg, "service": get_oscam_service_status()}


@router.get("/preview-configs")
def preview_oscam_configs(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    profiles: List[SoftcamProfile] = db.query(SoftcamProfile).order_by(SoftcamProfile.id.asc()).all()
    return {
        "oscam_conf": generate_oscam_conf(),
        "oscam_server": generate_oscam_server(profiles),
        "constant_cw": generate_constant_cw(profiles),
    }
