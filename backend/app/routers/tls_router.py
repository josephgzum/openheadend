"""Native HTTPS / TLS configuration, custom PEM upload, and self-signed cert generator."""

import asyncio
import os
import subprocess
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.auth import get_current_user, require_admin
from app.config import settings
from app.models import User
from app.services.dvb_hardware import get_primary_server_ip
from app.services.tls_manager import (
    generate_self_signed_cert,
    get_certs_dir,
    inspect_certificate,
    load_tls_config,
    save_tls_config,
    validate_cert_key_pair,
    validate_pem_strings,
)

router = APIRouter(prefix="/api/tls", tags=["tls"])


class TlsConfigUpdateRequest(BaseModel):
    enabled: bool = False
    cert_path: Optional[str] = Field(default=None, max_length=512)
    key_path: Optional[str] = Field(default=None, max_length=512)
    cert_pem: Optional[str] = Field(default=None, max_length=65536)
    key_pem: Optional[str] = Field(default=None, max_length=65536)


class SelfSignedCertRequest(BaseModel):
    common_name: Optional[str] = Field(default=None, max_length=255)
    extra_sans: Optional[str] = Field(default=None, max_length=512)
    days: int = Field(default=3650, ge=30, le=3650)
    enable_now: bool = True


def _build_status_payload(request: Request) -> dict:
    cfg = load_tls_config()
    cert_info = inspect_certificate(cfg["cert_path"])
    pair_valid, pair_message = validate_cert_key_pair(cfg["cert_path"], cfg["key_path"])
    server_ip = get_primary_server_ip()
    running_https = request.url.scheme == "https"
    configured_scheme = "https" if (cfg["enabled"] and pair_valid) else "http"
    target_url = f"{configured_scheme}://{server_ip}:{settings.PORT}"
    restart_required = (cfg["enabled"] and pair_valid and not running_https) or (
        not cfg["enabled"] and running_https
    )
    return {
        "enabled": bool(cfg["enabled"]),
        "cert_path": cfg["cert_path"],
        "key_path": cfg["key_path"],
        "pair_valid": pair_valid,
        "pair_message": pair_message,
        "cert_info": cert_info,
        "running_https": running_https,
        "restart_required": restart_required,
        "server_ip": server_ip,
        "port": settings.PORT,
        "target_url": target_url,
    }


@router.get("/status")
def get_tls_status(
    request: Request,
    _user: User = Depends(get_current_user),
) -> dict:
    return _build_status_payload(request)


@router.put("/config")
def update_tls_config(
    payload: TlsConfigUpdateRequest,
    request: Request,
    _admin: User = Depends(require_admin),
) -> dict:
    current = load_tls_config()
    cert_path = (payload.cert_path if payload.cert_path is not None else current["cert_path"]).strip()
    key_path = (payload.key_path if payload.key_path is not None else current["key_path"]).strip()

    has_cert_pem = bool((payload.cert_pem or "").strip())
    has_key_pem = bool((payload.key_pem or "").strip())
    if has_cert_pem or has_key_pem:
        if not (has_cert_pem and has_key_pem):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Debes pegar tanto el Certificado PEM como la Llave Privada PEM.",
            )
        ok, msg = validate_pem_strings(payload.cert_pem or "", payload.key_pem or "")
        if not ok:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
        certs_dir = get_certs_dir()
        certs_dir.mkdir(parents=True, exist_ok=True)
        custom_cert = certs_dir / "custom.crt"
        custom_key = certs_dir / "custom.key"
        custom_cert.write_text((payload.cert_pem or "").strip() + "\n", encoding="utf-8")
        custom_key.write_text((payload.key_pem or "").strip() + "\n", encoding="utf-8")
        try:
            os.chmod(custom_key, 0o600)
        except OSError:
            pass
        cert_path = str(custom_cert)
        key_path = str(custom_key)

    if payload.enabled:
        ok, msg = validate_cert_key_pair(cert_path, key_path)
        if not ok:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    save_tls_config({"enabled": payload.enabled, "cert_path": cert_path, "key_path": key_path})
    result = _build_status_payload(request)
    result["message"] = (
        "Configuración HTTPS/TLS guardada. Reinicia el panel para aplicar el nuevo protocolo."
        if result["restart_required"]
        else "Configuración HTTPS/TLS guardada."
    )
    return result


@router.post("/generate-self-signed")
def create_self_signed_certificate(
    payload: SelfSignedCertRequest,
    request: Request,
    _admin: User = Depends(require_admin),
) -> dict:
    ok, cert_path, key_path, message = generate_self_signed_cert(
        common_name=payload.common_name,
        extra_sans=payload.extra_sans,
        days=payload.days,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=message)

    current = load_tls_config()
    save_tls_config(
        {
            "enabled": True if payload.enable_now else bool(current["enabled"]),
            "cert_path": cert_path,
            "key_path": key_path,
        }
    )
    result = _build_status_payload(request)
    result["message"] = message
    return result


async def _delayed_panel_restart() -> None:
    await asyncio.sleep(1.0)
    cmd = ["/bin/systemctl", "restart", "openheadend.service"]
    if settings.USE_SUDO and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


@router.post("/restart-panel")
async def restart_panel_service(
    request: Request,
    _admin: User = Depends(require_admin),
) -> dict:
    info = _build_status_payload(request)
    asyncio.create_task(_delayed_panel_restart())
    return {
        "ok": True,
        "message": "Reiniciando servicio openheadend.service en 1 segundo...",
        "target_url": info["target_url"],
        "will_use_https": bool(info["enabled"] and info["pair_valid"]),
    }
