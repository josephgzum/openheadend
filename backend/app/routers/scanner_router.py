"""Frequency scanner endpoints (dvbv5-scan wizard & Multiplex creation from results)."""

import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import Adapter, Multiplex, ScanJob, ScanResult, User
from app.schemas import (
    CreateMultiplexFromScanRequest,
    ScanJobOut,
    ScanStartRequest,
)
from app.services.dvb_hardware import check_adapter_busy
from app.services.frequency_plans import PREDEFINED_PLANS
from app.services.mumudvb_config import generate_mumudvb_config, get_config_path, write_mumudvb_config
from app.services.scanner import scan_manager
from app.services.systemd_manager import control_service

router = APIRouter(prefix="/api/scanner", tags=["scanner"])


@router.get("/plans")
def list_plans(_user: User = Depends(get_current_user)) -> List[dict]:
    return PREDEFINED_PLANS


@router.post("/start", status_code=status.HTTP_202_ACCEPTED)
async def start_scan(
    payload: ScanStartRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    busy_info = check_adapter_busy(payload.adapter_num, payload.frontend_num)
    if busy_info["busy"]:
        mux = db.query(Multiplex).filter(Multiplex.card == payload.adapter_num).first()
        instance = mux.instance_name if mux else f"tuner{payload.adapter_num}"
        if not payload.stop_service_if_busy:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "ADAPTER_BUSY",
                    "message": f"El adaptador adapter{payload.adapter_num}/frontend{payload.frontend_num} está ocupado por PIDs {busy_info['pids']}.",
                    "service_instance": instance,
                    "pids": busy_info["pids"],
                    "processes": busy_info["processes"],
                },
            )
        ok, msg = control_service(instance, "stop")
        if not ok:
            raise HTTPException(
                status_code=500,
                detail=f"No se pudo detener {instance} antes de escanear: {msg}",
            )

    try:
        job_id = await scan_manager.start_scan(
            adapter_num=payload.adapter_num,
            frontend_num=payload.frontend_num,
            plan_id=payload.plan_id,
            delivery_system=payload.delivery_system,
            freq_khz=payload.freq_khz,
            bandwidth_mhz=payload.bandwidth_mhz or 6,
            channel_start=payload.channel_start,
            channel_end=payload.channel_end,
            sat_freq_mhz=payload.sat_freq_mhz,
            polarization=payload.polarization or "H",
            symbol_rate_ksps=payload.symbol_rate_ksps,
            lnb_type=payload.lnb_type or "UNIVERSAL",
            diseqc_port=payload.diseqc_port,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"ok": True, "job_id": job_id}


@router.post("/{job_id}/stop")
async def stop_scan(
    job_id: int,
    _user: User = Depends(get_current_user),
) -> dict:
    stopped = await scan_manager.stop_scan(job_id)
    if not stopped:
        raise HTTPException(status_code=404, detail="No hay un escaneo activo con ese ID.")
    return {"ok": True, "message": "Escaneo detenido."}


@router.get("/jobs", response_model=List[ScanJobOut])
def list_scan_jobs(
    limit: int = 20,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ScanJob]:
    return (
        db.query(ScanJob)
        .order_by(ScanJob.started_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )


@router.get("/jobs/{job_id}", response_model=ScanJobOut)
def get_scan_job(
    job_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScanJob:
    job = db.query(ScanJob).filter(ScanJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Trabajo de escaneo no encontrado.")
    return job


@router.post("/create-multiplex")
def create_multiplex_from_scan(
    payload: CreateMultiplexFromScanRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    results = (
        db.query(ScanResult)
        .filter(
            ScanResult.job_id == payload.job_id,
            ScanResult.frequency_hz == payload.frequency_hz,
        )
        .all()
    )
    if not results:
        raise HTTPException(
            status_code=404,
            detail="No se encontraron servicios para esa frecuencia en el escaneo seleccionado.",
        )

    sample = results[0]
    ds = sample.delivery_system.upper()
    is_sat = ds in ("DVBS", "DVBS2")

    # MuMuDVB expects kHz for terrestrial/cable and MHz for satellite
    freq_value = round(sample.frequency_hz / 1000) if is_sat else round(sample.frequency_hz / 1000)
    if is_sat and freq_value > 100000:
        freq_value = round(freq_value / 1000)

    bw_mhz = f"{round(sample.bandwidth_hz / 1_000_000)}MHz" if sample.bandwidth_hz else "6MHz"
    pol_short = sample.polarization[0].lower() if sample.polarization else ""
    srate_ksps = round(sample.symbol_rate / 1000) if sample.symbol_rate else None

    instance_name = f"tuner{payload.card}"
    port_http = payload.port_http or (settings.BASE_UNICAST_PORT + payload.card)
    adp = db.query(Adapter).filter(Adapter.adapter_num == payload.card).first()

    selected_sids_list = [{"sid": s} for s in payload.sids]

    mux = db.query(Multiplex).filter(Multiplex.instance_name == instance_name).first()
    if not mux:
        mux = Multiplex(instance_name=instance_name, name=payload.name, freq=freq_value)
        db.add(mux)

    mux.name = payload.name.strip()
    mux.adapter_id = adp.id if adp else None
    mux.card = payload.card
    mux.tuner = payload.tuner
    mux.delivery_system = ds
    mux.freq = freq_value
    mux.bandwidth = bw_mhz
    mux.pol = pol_short
    mux.srate = srate_ksps
    mux.autoconfiguration = payload.autoconfiguration
    mux.selected_sids = json.dumps(selected_sids_list)
    mux.unicast = True
    mux.ip_http = "0.0.0.0"
    mux.port_http = port_http
    mux.multicast_enabled = payload.multicast_enabled
    mux.autoconf_ip4 = payload.autoconf_ip4
    mux.autoconf_multicast_port = payload.autoconf_multicast_port
    mux.dvr_thread = False
    mux.dvr_buffer_size = 4096
    mux.ring_buffer_default_size = 524288
    mux.timeout_no_diff = 60
    mux.sap = False
    mux.rewrite_pat = True
    mux.rewrite_pmt = True
    mux.rewrite_sdt = True
    mux.filter_transport_error = False
    mux.raw_override = False
    mux.config_path = str(get_config_path(instance_name))
    mux.enabled = True

    db.commit()
    db.refresh(mux)

    content = generate_mumudvb_config(mux)
    ok, path_str, msg = write_mumudvb_config(mux.instance_name, content)
    mux.config_path = path_str
    db.commit()

    service_msg = ""
    if ok and payload.apply_and_start:
        svc_ok, service_msg = control_service(mux.instance_name, "restart")
        if not svc_ok:
            return {
                "ok": True,
                "multiplex_id": mux.id,
                "instance_name": mux.instance_name,
                "config_path": path_str,
                "warning": service_msg,
            }

    return {
        "ok": True,
        "multiplex_id": mux.id,
        "instance_name": mux.instance_name,
        "config_path": path_str,
        "message": service_msg or msg,
    }
