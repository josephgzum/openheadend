"""Physical DVB adapter management, hardware discovery, TBS symlinks, and systemd controls."""

import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Adapter, Multiplex, User
from app.schemas import AdapterOut, AdapterServiceActionRequest, AdapterUpdateRequest
from app.services.dvb_hardware import (
    check_adapter_busy,
    create_tbs_satellite_symlinks,
    discover_adapters,
)
from app.services.dvb_udev import (
    MODPROBE_CONF_PATH,
    UDEV_RULES_PATH,
    apply_dvb_persistence_rules,
    generate_modprobe_conf,
    generate_udev_rules,
    inspect_adapter_hardware_identity,
)
from app.services.systemd_manager import control_service, get_service_status

router = APIRouter(prefix="/api/adapters", tags=["adapters"])


def sync_adapters_with_hardware(db: Session) -> List[Adapter]:
    """Scan physical /dev/dvb adapters and synchronize records in SQLite."""
    detected = discover_adapters()
    detected_nums = {d.adapter_num for d in detected}

    # Mark missing adapters as not present
    for existing in db.query(Adapter).all():
        if existing.adapter_num not in detected_nums:
            existing.present = False

    for det in detected:
        row = db.query(Adapter).filter(Adapter.adapter_num == det.adapter_num).first()
        stds_json = json.dumps(det.supported_standards)
        default_std = "ISDBT" if "ISDBT" in det.supported_standards else (
            det.supported_standards[0] if det.supported_standards else "ISDBT"
        )
        hw = inspect_adapter_hardware_identity(det.adapter_num)
        if row:
            row.hardware_name = det.hardware_name
            row.frontend0_name = det.frontend0_name
            row.frontend1_name = det.frontend1_name
            row.has_frontend1 = det.has_frontend1
            row.sat_symlinks_ready = det.sat_symlinks_ready
            row.supported_standards = stds_json
            row.present = True
            if hw["driver_name"]:
                row.driver_name = hw["driver_name"]
            if hw["pci_slot"]:
                row.pci_slot = hw["pci_slot"]
            if hw["usb_serial"]:
                row.usb_serial = hw["usb_serial"]
            if hw["vendor_device"]:
                row.vendor_device = hw["vendor_device"]
            if hw["mac_address"] and not row.mac_address:
                row.mac_address = hw["mac_address"]
            if row.pinned_adapter_num is None:
                row.pinned_adapter_num = det.adapter_num
            if not row.service_instance:
                row.service_instance = f"tuner{det.adapter_num}"
        else:
            db.add(
                Adapter(
                    adapter_num=det.adapter_num,
                    alias=f"Tuner {det.adapter_num}",
                    hardware_name=det.hardware_name,
                    frontend0_name=det.frontend0_name,
                    frontend1_name=det.frontend1_name,
                    has_frontend1=det.has_frontend1,
                    sat_symlinks_ready=det.sat_symlinks_ready,
                    active_frontend=0,
                    active_standard=default_std,
                    supported_standards=stds_json,
                    service_instance=f"tuner{det.adapter_num}",
                    present=True,
                    driver_name=hw["driver_name"],
                    pci_slot=hw["pci_slot"],
                    usb_serial=hw["usb_serial"],
                    mac_address=hw["mac_address"],
                    vendor_device=hw["vendor_device"],
                    pinned_adapter_num=det.adapter_num,
                    persist_sat_symlinks=det.sat_symlinks_ready,
                )
            )
    db.commit()
    return db.query(Adapter).order_by(Adapter.adapter_num.asc()).all()


def _serialize_adapter(adp: Adapter, db: Session) -> AdapterOut:
    mux = (
        db.query(Multiplex)
        .filter(Multiplex.card == adp.adapter_num)
        .order_by(Multiplex.id.asc())
        .first()
    )
    instance = mux.instance_name if mux else (adp.service_instance or f"tuner{adp.adapter_num}")
    svc = get_service_status(instance)
    busy_info = check_adapter_busy(adp.adapter_num, adp.active_frontend)
    try:
        supported = json.loads(adp.supported_standards or "[]")
    except json.JSONDecodeError:
        supported = []

    return AdapterOut(
        id=adp.id,
        adapter_num=adp.adapter_num,
        alias=adp.alias or f"Tuner {adp.adapter_num}",
        hardware_name=adp.hardware_name,
        frontend0_name=adp.frontend0_name,
        frontend1_name=adp.frontend1_name,
        has_frontend1=adp.has_frontend1,
        sat_symlinks_ready=adp.sat_symlinks_ready,
        active_frontend=adp.active_frontend,
        active_standard=adp.active_standard,
        supported_standards=supported,
        service_instance=instance,
        service_status=str(svc.get("status", "inactive")),
        enabled_on_boot=bool(svc.get("enabled", False)),
        present=adp.present,
        busy=bool(busy_info.get("busy", False)),
        busy_pids=list(busy_info.get("pids", [])),
        multiplex_id=mux.id if mux else None,
        multiplex_name=mux.name if mux else None,
        driver_name=adp.driver_name or "",
        pci_slot=adp.pci_slot or "",
        usb_serial=adp.usb_serial or "",
        mac_address=adp.mac_address or "",
        vendor_device=adp.vendor_device or "",
        pinned_adapter_num=adp.pinned_adapter_num,
        persist_sat_symlinks=bool(adp.persist_sat_symlinks),
    )


@router.get("", response_model=List[AdapterOut])
def list_adapters(
    refresh: bool = False,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AdapterOut]:
    if refresh or db.query(Adapter).count() == 0:
        adapters = sync_adapters_with_hardware(db)
    else:
        adapters = db.query(Adapter).order_by(Adapter.adapter_num.asc()).all()
    return [_serialize_adapter(a, db) for a in adapters]


@router.post("/detect", response_model=List[AdapterOut])
def detect_adapters(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AdapterOut]:
    adapters = sync_adapters_with_hardware(db)
    return [_serialize_adapter(a, db) for a in adapters]


@router.get("/udev/preview")
def preview_udev_persistence(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    adapters = db.query(Adapter).order_by(Adapter.adapter_num.asc()).all()
    return {
        "udev_path": UDEV_RULES_PATH,
        "modprobe_path": MODPROBE_CONF_PATH,
        "udev_rules": generate_udev_rules(adapters),
        "modprobe_conf": generate_modprobe_conf(adapters),
    }


@router.post("/udev/apply")
def apply_udev_persistence(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    adapters = db.query(Adapter).order_by(Adapter.adapter_num.asc()).all()
    ok, msg = apply_dvb_persistence_rules(adapters)
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    return {
        "ok": True,
        "message": msg,
        "udev_path": UDEV_RULES_PATH,
        "modprobe_path": MODPROBE_CONF_PATH,
    }


@router.put("/{adapter_num}", response_model=AdapterOut)
def update_adapter(
    adapter_num: int,
    payload: AdapterUpdateRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AdapterOut:
    adp = db.query(Adapter).filter(Adapter.adapter_num == adapter_num).first()
    if not adp:
        raise HTTPException(status_code=404, detail=f"Adaptador adapter{adapter_num} no encontrado.")

    if payload.alias is not None:
        adp.alias = payload.alias.strip()
    if payload.active_standard is not None:
        std = payload.active_standard.strip().upper()
        adp.active_standard = std
        if payload.active_frontend is None:
            adp.active_frontend = 1 if std in ("DVBS", "DVBS2") and adp.has_frontend1 else 0
    if payload.active_frontend is not None:
        if payload.active_frontend == 1 and not adp.has_frontend1:
            raise HTTPException(
                status_code=400,
                detail=f"adapter{adapter_num} no dispone de frontend1 (satélite).",
            )
        adp.active_frontend = payload.active_frontend
    if payload.pinned_adapter_num is not None:
        adp.pinned_adapter_num = payload.pinned_adapter_num
    if payload.persist_sat_symlinks is not None:
        adp.persist_sat_symlinks = payload.persist_sat_symlinks
    if payload.mac_address is not None:
        adp.mac_address = payload.mac_address.strip().lower()

    db.commit()
    db.refresh(adp)
    return _serialize_adapter(adp, db)


@router.post("/{adapter_num}/sat-symlinks")
def create_sat_symlinks_endpoint(
    adapter_num: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ok, message = create_tbs_satellite_symlinks(adapter_num)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    adp = db.query(Adapter).filter(Adapter.adapter_num == adapter_num).first()
    if adp:
        adp.sat_symlinks_ready = True
        db.commit()
    return {"ok": True, "message": message}


@router.post("/{adapter_num}/service")
def control_adapter_service(
    adapter_num: int,
    payload: AdapterServiceActionRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    mux = db.query(Multiplex).filter(Multiplex.card == adapter_num).first()
    adp = db.query(Adapter).filter(Adapter.adapter_num == adapter_num).first()
    instance = (
        mux.instance_name
        if mux
        else (adp.service_instance if adp and adp.service_instance else f"tuner{adapter_num}")
    )
    ok, message = control_service(instance, payload.action)
    if not ok:
        raise HTTPException(status_code=500, detail=message)
    svc = get_service_status(instance)
    if adp:
        adp.enabled_on_boot = bool(svc.get("enabled", False))
        db.commit()
    return {"ok": True, "message": message, "service": svc}


@router.get("/{adapter_num}/busy")
def get_adapter_busy(
    adapter_num: int,
    frontend: int = 0,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    info = check_adapter_busy(adapter_num, frontend)
    mux = db.query(Multiplex).filter(Multiplex.card == adapter_num).first()
    instance = mux.instance_name if mux else f"tuner{adapter_num}"
    svc = get_service_status(instance)
    return {
        "adapter_num": adapter_num,
        "frontend_num": frontend,
        "busy": info["busy"],
        "pids": info["pids"],
        "processes": info["processes"],
        "service_instance": instance,
        "service_status": svc["status"],
    }
