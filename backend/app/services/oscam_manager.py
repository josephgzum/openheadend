"""Managed OSCam sidecar service: config generator, systemd control, and live XML status parser."""

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import SoftcamProfile

OSCAM_INTERNAL_USER = "openheadend"
OSCAM_INTERNAL_PASS = "openheadend_local_api"
ALLOWED_OSCAM_ACTIONS = {"start", "stop", "restart", "enable", "disable"}


def slugify_reader_label(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (text or "").strip().lower()).strip("_")
    return (slug[:48] or "softcam")


def detect_oscam_binary() -> Optional[str]:
    for candidate in (settings.OSCAM_BIN, "/usr/local/bin/oscam", "/usr/bin/oscam", shutil.which("oscam") or ""):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def generate_oscam_conf(webif_port: Optional[int] = None) -> str:
    port = int(webif_port or settings.OSCAM_WEBIF_PORT)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"""# OpenHeadend Managed OSCam Configuration ({now_iso})
[global]
logfile                       = stdout
nice                          = -1
clienttimeout                 = 5000
fallbacktimeout               = 2500
clientmaxidle                 = 0
preferlocalcards              = 1
lb_mode                       = 1
lb_save                       = 0

[dvbapi]
enabled                       = 1
au                            = 1
pmt_mode                      = 4
request_mode                  = 1
delayer                       = 60
user                          = openheadend_dvbapi
boxtype                       = pc-nodmx

[webif]
httpport                      = 127.0.0.1:{port}
httpuser                      = {OSCAM_INTERNAL_USER}
httppwd                       = {OSCAM_INTERNAL_PASS}
httpallowed                   = 127.0.0.1
httprefresh                   = 0
"""


def generate_oscam_user() -> str:
    groups = ",".join(str(g) for g in range(1, 65))
    return f"""# OpenHeadend Managed OSCam DVBAPI User
[account]
user                          = openheadend_dvbapi
au                            = 1
group                         = {groups}
keepalive                     = 1
"""


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def generate_oscam_server(profiles: List[Any], config_dir: Optional[str] = None) -> str:
    """Generate oscam.server with one [reader] block per enabled SoftcamProfile."""
    cfg_dir = config_dir or settings.OSCAM_CONFIG_DIR
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines: List[str] = [f"# OpenHeadend Managed OSCam Readers ({now_iso})", ""]

    enabled_profiles = [p for p in profiles if bool(_get(p, "enabled", True))]
    if not enabled_profiles:
        lines.append("# No hay perfiles Softcam activos configurados.")
        return "\n".join(lines) + "\n"

    for p in enabled_profiles:
        label = str(_get(p, "name") or slugify_reader_label(_get(p, "display_name", "softcam")))
        proto = str(_get(p, "protocol", "newcamd")).lower()
        host = str(_get(p, "host", "")).strip()
        port = int(_get(p, "port", 10000) or 10000)
        user = str(_get(p, "username", "")).strip()
        pwd = str(_get(p, "password", "")).strip()
        des_key = re.sub(r"\s+", "", str(_get(p, "des_key", "0102030405060708091011121314") or ""))
        caid = str(_get(p, "caid", "")).strip()
        ident = str(_get(p, "ident", "")).strip()
        group_num = int(_get(p, "group_num", 1) or 1)
        fallback = bool(_get(p, "fallback", False))
        reconnect_timeout = int(_get(p, "reconnect_timeout", 20) or 20)

        lines.append("[reader]")
        lines.append(f"label                         = {label}")
        lines.append("enable                        = 1")

        if proto == "constcw":
            lines.append("protocol                      = constcw")
            lines.append(f"device                        = {cfg_dir}/constant.cw")
        elif proto == "newcamd":
            lines.append("protocol                      = newcamd")
            lines.append(f"device                        = {host},{port}")
            lines.append(f"key                           = {des_key or '0102030405060708091011121314'}")
            if user:
                lines.append(f"user                          = {user}")
            if pwd:
                lines.append(f"password                      = {pwd}")
            lines.append("disableserverfilter           = 1")
            lines.append("connectoninit                 = 1")
        else:
            # cs378x / camd35
            lines.append(f"protocol                      = {proto}")
            lines.append(f"device                        = {host},{port}")
            if user:
                lines.append(f"user                          = {user}")
            if pwd:
                lines.append(f"password                      = {pwd}")
            lines.append("keepalive                     = 1")

        if caid:
            lines.append(f"caid                          = {caid}")
        if ident:
            lines.append(f"ident                         = {ident}")
        lines.append(f"group                         = {group_num}")
        lines.append(f"fallback                      = {1 if fallback else 0}")
        lines.append("inactivitytimeout             = 30")
        lines.append(f"reconnecttimeout              = {reconnect_timeout}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def generate_constant_cw(profiles: List[Any]) -> str:
    lines: List[str] = ["# OpenHeadend Managed ConstCW / BISS Keys"]
    for p in profiles:
        if bool(_get(p, "enabled", True)) and str(_get(p, "protocol", "")).lower() == "constcw":
            raw = str(_get(p, "constcw_entries", "") or "").strip()
            if raw:
                lines.append(f"# Profile: {_get(p, 'display_name', _get(p, 'name', ''))}")
                for row in raw.splitlines():
                    cleaned = row.strip()
                    if cleaned and not cleaned.startswith("#"):
                        lines.append(cleaned)
    return "\n".join(lines) + "\n"


def _write_file_safe(path: Path, content: str) -> Tuple[bool, str]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return True, str(path)
    except PermissionError:
        if settings.USE_SUDO and os.geteuid() != 0:
            subprocess.run(["sudo", "-n", "/bin/mkdir", "-p", str(path.parent)], check=False, timeout=5.0)
            proc = subprocess.run(
                ["sudo", "-n", "/usr/bin/tee", str(path)],
                input=content,
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if proc.returncode == 0:
                return True, str(path)
            return False, f"Error escribiendo {path}: {proc.stderr.strip()}"
        return False, f"Sin permisos de escritura en {path}"
    except OSError as exc:
        return False, f"Error escribiendo {path}: {exc}"


def control_oscam_service(action: str) -> Tuple[bool, str]:
    if action not in ALLOWED_OSCAM_ACTIONS:
        return False, f"Acción no permitida: {action}"
    unit = settings.OSCAM_SERVICE_NAME
    cmd = ["/bin/systemctl", action, unit]
    if settings.USE_SUDO and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0, check=False)
        if proc.returncode == 0:
            return True, f"Servicio {unit}: acción '{action}' ejecutada correctamente."
        err = (proc.stderr or proc.stdout).strip()
        return False, f"Error en systemctl {action} {unit}: {err or f'código {proc.returncode}'}"
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return False, f"No se pudo controlar {unit}: {exc}"


def get_oscam_service_status() -> Dict[str, Any]:
    binary = detect_oscam_binary()
    unit = settings.OSCAM_SERVICE_NAME
    status_info: Dict[str, Any] = {
        "unit": unit,
        "binary_installed": binary is not None,
        "binary_path": binary or "",
        "config_dir": settings.OSCAM_CONFIG_DIR,
        "status": "inactive",
        "enabled": False,
        "main_pid": 0,
    }
    try:
        proc = subprocess.run(
            ["/bin/systemctl", "show", unit, "--property=ActiveState,UnitFileState,MainPID", "--no-pager"],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        if proc.returncode == 0:
            props: Dict[str, str] = {}
            for line in proc.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    props[k.strip()] = v.strip()
            status_info["status"] = props.get("ActiveState", "inactive")
            status_info["enabled"] = props.get("UnitFileState", "") == "enabled"
            try:
                status_info["main_pid"] = int(props.get("MainPID", "0"))
            except ValueError:
                status_info["main_pid"] = 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return status_info


def sync_and_apply_oscam_configs(db: Session, restart_service: bool = True) -> Tuple[bool, str]:
    """Write oscam.conf, oscam.user, oscam.server, constant.cw and restart openheadend-oscam.service."""
    profiles = db.query(SoftcamProfile).order_by(SoftcamProfile.id.asc()).all()
    cfg_dir = Path(settings.OSCAM_CONFIG_DIR)

    files = {
        cfg_dir / "oscam.conf": generate_oscam_conf(),
        cfg_dir / "oscam.user": generate_oscam_user(),
        cfg_dir / "oscam.server": generate_oscam_server(profiles),
        cfg_dir / "constant.cw": generate_constant_cw(profiles),
    }

    for path, content in files.items():
        ok, msg = _write_file_safe(path, content)
        if not ok:
            return False, msg

    if not restart_service:
        return True, "Archivos de OSCam generados correctamente."

    if not detect_oscam_binary():
        return True, "Archivos de OSCam guardados (instale el binario 'oscam' para iniciar el servicio)."

    has_enabled = any(p.enabled for p in profiles)
    if has_enabled:
        return control_oscam_service("restart")
    return control_oscam_service("stop")


def parse_oscam_status_xml(xml_text: str) -> Dict[str, Dict[str, Any]]:
    """Parse OSCam `/oscamapi.html?part=status` XML into per-reader live metrics."""
    readers: Dict[str, Dict[str, Any]] = {}
    if not xml_text or "<oscam" not in xml_text:
        return readers
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return readers

    for client in root.findall(".//status/client"):
        ctype = (client.attrib.get("type") or "").lower()
        # 'p' = proxy reader (newcamd/cs378x/camd35), 'r' = local/constcw reader
        if ctype not in ("p", "r"):
            continue
        name = (client.attrib.get("name") or "").strip()
        if not name:
            continue

        conn_el = client.find("connection")
        req_el = client.find("request")
        raw_status = (conn_el.text or "").strip().upper() if conn_el is not None else "OFFLINE"
        connected = raw_status in ("CONNECTED", "CARDOK", "ONLINE", "OK")

        ecm_time_ms: Optional[int] = None
        current_caid = ""
        if req_el is not None:
            rt = req_el.attrib.get("ecm_time") or req_el.attrib.get("ecms") or ""
            if str(rt).isdigit():
                ecm_time_ms = int(rt)
            current_caid = (req_el.attrib.get("caid") or "").strip()

        def _int_attr(attr_name: str) -> int:
            raw = client.attrib.get(attr_name)
            if raw is None and req_el is not None:
                raw = req_el.attrib.get(attr_name)
            try:
                return int(raw) if raw is not None else 0
            except ValueError:
                return 0

        readers[name] = {
            "connected": connected,
            "status_text": raw_status or ("CONNECTED" if connected else "OFFLINE"),
            "ecm_time_ms": ecm_time_ms,
            "ecm_ok": _int_attr("ecmok") or _int_attr("cwok"),
            "ecm_nok": _int_attr("ecmnok") or _int_attr("cwnok"),
            "current_caid": current_caid,
        }

    return readers


async def fetch_oscam_live_status() -> Dict[str, Dict[str, Any]]:
    """Query localhost OSCam WebIf XML API for live reader connectivity and ECM latency."""
    url = f"http://127.0.0.1:{settings.OSCAM_WEBIF_PORT}/oscamapi.html?part=status"
    timeout = httpx.Timeout(2.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                url,
                auth=httpx.DigestAuth(OSCAM_INTERNAL_USER, OSCAM_INTERNAL_PASS),
            )
            if resp.status_code == 401:
                resp = await client.get(
                    url,
                    auth=(OSCAM_INTERNAL_USER, OSCAM_INTERNAL_PASS),
                )
            if resp.status_code == 200:
                return parse_oscam_status_xml(resp.text)
    except Exception:
        pass
    return {}
