"""Multiplex CRUD and MuMuDVB 2.1.0 .conf generation / raw editing endpoints."""

import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Adapter, Multiplex, User
from app.schemas import (
    AdapterServiceActionRequest,
    MultiplexBase,
    MultiplexCreateRequest,
    MultiplexOut,
    MultiplexRawConfigRequest,
    MultiplexUpdateRequest,
    SelectedSidItem,
)
from app.services.mumudvb_config import (
    discover_existing_configs,
    generate_mumudvb_config,
    get_config_path,
    read_mumudvb_config,
    write_mumudvb_config,
)
from app.services.systemd_manager import control_service, get_service_status

router = APIRouter(prefix="/api/multiplexes", tags=["multiplexes"])


def _serialize_multiplex(mux: Multiplex) -> MultiplexOut:
    try:
        sids_raw = json.loads(mux.selected_sids or "[]")
    except json.JSONDecodeError:
        sids_raw = []
    sids = [
        SelectedSidItem(**item) if isinstance(item, dict) else SelectedSidItem(sid=int(item))
        for item in sids_raw
    ]
    svc = get_service_status(mux.instance_name)
    generated = generate_mumudvb_config(mux)
    disk_raw = read_mumudvb_config(mux.instance_name)

    return MultiplexOut(
        id=mux.id,
        name=mux.name,
        instance_name=mux.instance_name,
        adapter_id=mux.adapter_id,
        card=mux.card,
        tuner=mux.tuner,
        delivery_system=mux.delivery_system,
        freq=mux.freq,
        bandwidth=mux.bandwidth,
        pol=mux.pol,
        srate=mux.srate,
        modulation=mux.modulation,
        coderate=mux.coderate,
        lnb_type=mux.lnb_type,
        lnb_lof1=mux.lnb_lof1,
        lnb_lof2=mux.lnb_lof2,
        lnb_slof=mux.lnb_slof,
        diseqc_port=mux.diseqc_port,
        autoconfiguration=mux.autoconfiguration,
        selected_sids=sids,
        unicast=mux.unicast,
        ip_http=mux.ip_http,
        port_http=mux.port_http,
        multicast_enabled=mux.multicast_enabled,
        autoconf_ip4=mux.autoconf_ip4,
        autoconf_multicast_port=mux.autoconf_multicast_port,
        multicast_auto_join=mux.multicast_auto_join,
        multicast_ttl=mux.multicast_ttl,
        multicast_iface4=mux.multicast_iface4,
        dvr_thread=mux.dvr_thread,
        dvr_buffer_size=getattr(mux, "dvr_buffer_size", 4096) or 4096,
        dvr_thread_buffer_size=mux.dvr_thread_buffer_size,
        ring_buffer_default_size=mux.ring_buffer_default_size,
        timeout_no_diff=getattr(mux, "timeout_no_diff", 60) or 60,
        sap=bool(getattr(mux, "sap", False)),
        rewrite_pat=mux.rewrite_pat,
        rewrite_pmt=mux.rewrite_pmt,
        rewrite_sdt=mux.rewrite_sdt,
        filter_transport_error=mux.filter_transport_error,
        sort_eit=mux.sort_eit,
        scam_support=bool(getattr(mux, "scam_support", False)),
        softcam_id=getattr(mux, "softcam_id", None),
        decsa_delay=getattr(mux, "decsa_delay", 500000) or 500000,
        send_delay=getattr(mux, "send_delay", 1500000) or 1500000,
        dont_send_scrambled=bool(getattr(mux, "dont_send_scrambled", False)),
        extra_directives=mux.extra_directives,
        raw_override=mux.raw_override,
        raw_config=mux.raw_config or disk_raw or generated,
        enabled=mux.enabled,
        on_demand=bool(getattr(mux, "on_demand", False)),
        on_demand_idle_seconds=getattr(mux, "on_demand_idle_seconds", 60) or 60,
        config_path=mux.config_path or str(get_config_path(mux.instance_name)),
        generated_config=generated,
        service_status=str(svc.get("status", "inactive")),
        created_at=mux.created_at,
        updated_at=mux.updated_at,
    )


def _apply_payload_to_model(mux: Multiplex, payload: MultiplexBase, db: Session) -> None:
    adp = db.query(Adapter).filter(Adapter.adapter_num == payload.card).first()
    mux.name = payload.name.strip()
    mux.adapter_id = adp.id if adp else None
    mux.card = payload.card
    mux.tuner = payload.tuner
    mux.delivery_system = payload.delivery_system.strip().upper()
    mux.freq = payload.freq
    mux.bandwidth = payload.bandwidth
    mux.pol = payload.pol
    mux.srate = payload.srate
    mux.modulation = payload.modulation
    mux.coderate = payload.coderate
    mux.lnb_type = payload.lnb_type
    mux.lnb_lof1 = payload.lnb_lof1
    mux.lnb_lof2 = payload.lnb_lof2
    mux.lnb_slof = payload.lnb_slof
    mux.diseqc_port = payload.diseqc_port
    mux.autoconfiguration = payload.autoconfiguration
    mux.selected_sids = json.dumps([s.model_dump() for s in payload.selected_sids])
    mux.unicast = payload.unicast
    mux.ip_http = payload.ip_http
    mux.port_http = payload.port_http
    mux.multicast_enabled = payload.multicast_enabled
    mux.autoconf_ip4 = payload.autoconf_ip4
    mux.autoconf_multicast_port = payload.autoconf_multicast_port
    mux.multicast_auto_join = payload.multicast_auto_join
    mux.multicast_ttl = payload.multicast_ttl
    mux.multicast_iface4 = payload.multicast_iface4
    mux.dvr_thread = payload.dvr_thread
    mux.dvr_buffer_size = payload.dvr_buffer_size
    mux.dvr_thread_buffer_size = payload.dvr_thread_buffer_size
    mux.ring_buffer_default_size = payload.ring_buffer_default_size
    mux.timeout_no_diff = payload.timeout_no_diff
    mux.sap = payload.sap
    mux.rewrite_pat = payload.rewrite_pat
    mux.rewrite_pmt = payload.rewrite_pmt
    mux.rewrite_sdt = payload.rewrite_sdt
    mux.filter_transport_error = payload.filter_transport_error
    mux.sort_eit = payload.sort_eit
    mux.scam_support = payload.scam_support
    mux.softcam_id = payload.softcam_id
    mux.decsa_delay = payload.decsa_delay
    mux.send_delay = payload.send_delay
    mux.dont_send_scrambled = payload.dont_send_scrambled
    mux.extra_directives = payload.extra_directives
    mux.raw_override = payload.raw_override
    mux.raw_config = payload.raw_config
    mux.enabled = payload.enabled
    mux.on_demand = payload.on_demand
    mux.on_demand_idle_seconds = payload.on_demand_idle_seconds


def sync_existing_multiplexes(db: Session) -> int:
    """Import existing /etc/mumudvb/configs/*.conf files into SQLite without modifying disk files."""
    imported = 0
    for instance_name, path_str, parsed in discover_existing_configs():
        if db.query(Multiplex).filter(Multiplex.instance_name == instance_name).first():
            continue
        adp = db.query(Adapter).filter(Adapter.adapter_num == parsed["card"]).first()
        mux = Multiplex(
            name=parsed["name"],
            instance_name=instance_name,
            adapter_id=adp.id if adp else None,
            card=parsed["card"],
            tuner=parsed["tuner"],
            delivery_system=parsed["delivery_system"],
            freq=parsed["freq"],
            bandwidth=parsed["bandwidth"],
            pol=parsed["pol"],
            srate=parsed["srate"],
            modulation=parsed["modulation"],
            coderate=parsed["coderate"],
            lnb_type=parsed["lnb_type"],
            lnb_lof1=parsed["lnb_lof1"],
            lnb_lof2=parsed["lnb_lof2"],
            lnb_slof=parsed["lnb_slof"],
            diseqc_port=parsed["diseqc_port"],
            autoconfiguration=parsed["autoconfiguration"],
            selected_sids=json.dumps(parsed["selected_sids"]),
            unicast=parsed["unicast"],
            ip_http=parsed["ip_http"],
            port_http=parsed["port_http"],
            multicast_enabled=parsed["multicast_enabled"],
            autoconf_ip4=parsed["autoconf_ip4"],
            autoconf_multicast_port=parsed["autoconf_multicast_port"],
            multicast_auto_join=parsed["multicast_auto_join"],
            multicast_ttl=parsed["multicast_ttl"],
            multicast_iface4=parsed["multicast_iface4"],
            dvr_thread=parsed["dvr_thread"],
            dvr_buffer_size=parsed["dvr_buffer_size"],
            dvr_thread_buffer_size=parsed["dvr_thread_buffer_size"],
            ring_buffer_default_size=parsed["ring_buffer_default_size"],
            timeout_no_diff=parsed["timeout_no_diff"],
            sap=parsed["sap"],
            rewrite_pat=parsed["rewrite_pat"],
            rewrite_pmt=parsed["rewrite_pmt"],
            rewrite_sdt=parsed["rewrite_sdt"],
            filter_transport_error=parsed["filter_transport_error"],
            sort_eit=parsed["sort_eit"],
            scam_support=parsed["scam_support"],
            decsa_delay=parsed["decsa_delay"],
            send_delay=parsed["send_delay"],
            dont_send_scrambled=parsed["dont_send_scrambled"],
            raw_override=True,
            raw_config=parsed["raw_config"],
            config_path=path_str,
            enabled=True,
        )
        db.add(mux)
        imported += 1
    if imported > 0:
        db.commit()
    return imported


@router.get("", response_model=List[MultiplexOut])
def list_multiplexes(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MultiplexOut]:
    rows = db.query(Multiplex).order_by(Multiplex.card.asc(), Multiplex.id.asc()).all()
    return [_serialize_multiplex(m) for m in rows]


@router.post("/import-existing")
def import_existing_multiplexes(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    count = sync_existing_multiplexes(db)
    return {
        "ok": True,
        "imported": count,
        "message": (
            f"Se importaron {count} archivos .conf existentes sin modificar el disco."
            if count > 0
            else "Todos los archivos .conf existentes ya estaban importados."
        ),
    }


@router.post("/restart-all")
def restart_all_multiplexes(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Restart all enabled MuMuDVB multiplex services."""
    rows = db.query(Multiplex).filter(Multiplex.enabled.is_(True)).order_by(Multiplex.card.asc()).all()
    restarted: List[str] = []
    errors: List[str] = []
    for mux in rows:
        ok, msg = control_service(mux.instance_name, "restart")
        if ok:
            restarted.append(mux.instance_name)
        else:
            errors.append(f"{mux.instance_name}: {msg}")
    return {
        "ok": len(errors) == 0,
        "restarted": restarted,
        "errors": errors,
        "message": (
            f"Reiniciados {len(restarted)} tuners ({', '.join(restarted)})."
            if restarted
            else "No hay múltiplex habilitados para reiniciar."
        ),
    }


@router.post("/preview-config")
def preview_config(
    payload: MultiplexBase,
    _user: User = Depends(get_current_user),
) -> dict:
    data = payload.model_dump()
    if not data.get("instance_name"):
        data["instance_name"] = f"tuner{payload.card}"
    return {"config": generate_mumudvb_config(data)}


@router.post("", response_model=MultiplexOut, status_code=status.HTTP_201_CREATED)
def create_multiplex(
    payload: MultiplexCreateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MultiplexOut:
    instance_name = (payload.instance_name or f"tuner{payload.card}").strip()
    if db.query(Multiplex).filter(Multiplex.instance_name == instance_name).first():
        raise HTTPException(
            status_code=409,
            detail=f"Ya existe un múltiplex con la instancia '{instance_name}'.",
        )

    mux = Multiplex(instance_name=instance_name, name=payload.name, freq=payload.freq)
    _apply_payload_to_model(mux, payload, db)
    mux.config_path = str(get_config_path(instance_name))
    db.add(mux)
    db.commit()
    db.refresh(mux)

    content = generate_mumudvb_config(mux)
    ok, path_str, msg = write_mumudvb_config(mux.instance_name, content)
    if not ok and payload.apply_and_restart:
        raise HTTPException(status_code=500, detail=msg)
    mux.config_path = path_str
    db.commit()

    if payload.apply_and_restart:
        svc_ok, svc_msg = control_service(mux.instance_name, "restart")
        if not svc_ok:
            raise HTTPException(status_code=500, detail=svc_msg)

    return _serialize_multiplex(mux)


@router.get("/{mux_id}", response_model=MultiplexOut)
def get_multiplex(
    mux_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MultiplexOut:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")
    return _serialize_multiplex(mux)


@router.put("/{mux_id}", response_model=MultiplexOut)
def update_multiplex(
    mux_id: int,
    payload: MultiplexUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MultiplexOut:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")

    if payload.instance_name and payload.instance_name != mux.instance_name:
        exists = db.query(Multiplex).filter(Multiplex.instance_name == payload.instance_name).first()
        if exists:
            raise HTTPException(status_code=409, detail=f"La instancia '{payload.instance_name}' ya está en uso.")
        mux.instance_name = payload.instance_name.strip()

    _apply_payload_to_model(mux, payload, db)
    content = generate_mumudvb_config(mux)
    ok, path_str, msg = write_mumudvb_config(mux.instance_name, content)
    mux.config_path = path_str
    db.commit()
    db.refresh(mux)

    if not ok and payload.apply_and_restart:
        raise HTTPException(status_code=500, detail=msg)

    if payload.apply_and_restart:
        svc_ok, svc_msg = control_service(mux.instance_name, "restart")
        if not svc_ok:
            raise HTTPException(status_code=500, detail=svc_msg)

    return _serialize_multiplex(mux)


@router.put("/{mux_id}/raw-config", response_model=MultiplexOut)
def update_raw_config(
    mux_id: int,
    payload: MultiplexRawConfigRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MultiplexOut:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")

    mux.raw_override = payload.raw_override
    mux.raw_config = payload.raw_config
    content = payload.raw_config.strip() + "\n" if payload.raw_override else generate_mumudvb_config(mux)
    ok, path_str, msg = write_mumudvb_config(mux.instance_name, content)
    mux.config_path = path_str
    db.commit()
    db.refresh(mux)

    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    if payload.apply_and_restart:
        svc_ok, svc_msg = control_service(mux.instance_name, "restart")
        if not svc_ok:
            raise HTTPException(status_code=500, detail=svc_msg)
    return _serialize_multiplex(mux)


@router.post("/{mux_id}/apply")
def apply_multiplex(
    mux_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")

    content = generate_mumudvb_config(mux)
    ok, path_str, msg = write_mumudvb_config(mux.instance_name, content)
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    mux.config_path = path_str
    db.commit()

    svc_ok, svc_msg = control_service(mux.instance_name, "restart")
    if not svc_ok:
        raise HTTPException(status_code=500, detail=svc_msg)
    return {"ok": True, "config_path": path_str, "message": svc_msg}


@router.post("/{mux_id}/service")
def control_multiplex_service(
    mux_id: int,
    payload: AdapterServiceActionRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")
    ok, msg = control_service(mux.instance_name, payload.action)
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    return {"ok": True, "message": msg, "service": get_service_status(mux.instance_name)}


@router.delete("/{mux_id}")
def delete_multiplex(
    mux_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")
    control_service(mux.instance_name, "stop")
    db.delete(mux)
    db.commit()
    return {"ok": True, "message": f"Múltiplex '{mux.name}' eliminado."}
