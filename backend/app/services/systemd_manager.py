"""Systemd unit control and journalctl streaming for mumudvb@.service."""

import asyncio
import os
import re
import subprocess
from typing import AsyncGenerator, Dict, List, Optional, Tuple

from app.config import settings

INSTANCE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,48}$")
ALLOWED_ACTIONS = {"start", "stop", "restart", "enable", "disable", "reload"}

MUMUDVB_UNIT_PATH = "/etc/systemd/system/mumudvb@.service"
MUMUDVB_UNIT_TEMPLATE = """[Unit]
Description=MuMuDVB 2.1.0 DVB Streaming Instance (%i)
After=network-online.target systemd-udev-settle.service
Wants=network-online.target

[Service]
Type=simple
RuntimeDirectory=mumudvb
RuntimeDirectoryMode=0755
RuntimeDirectoryPreserve=yes
ExecStart=/usr/local/bin/mumudvb -d -v -c /etc/mumudvb/configs/%i.conf
Restart=always
RestartSec=3
Nice=-5
LimitNOFILE=65536
StandardOutput=journal
StandardError=journal
SyslogIdentifier=mumudvb-%i

[Install]
WantedBy=multi-user.target
"""


def render_mumudvb_service_unit() -> str:
    """Return canonical mumudvb@.service content with persistent RuntimeDirectory=mumudvb."""
    return MUMUDVB_UNIT_TEMPLATE


def ensure_mumudvb_runtime_directory_in_unit(unit_content: str) -> str:
    """Ensure RuntimeDirectory=mumudvb and RuntimeDirectoryPreserve=yes exist inside [Service]."""
    has_rd = re.search(r"^\s*RuntimeDirectory\s*=\s*mumudvb\b", unit_content, re.MULTILINE) is not None
    has_preserve = (
        re.search(r"^\s*RuntimeDirectoryPreserve\s*=\s*yes\b", unit_content, re.MULTILINE) is not None
    )
    if has_rd and has_preserve:
        return unit_content

    inject_lines: List[str] = []
    if not has_rd:
        inject_lines.append("RuntimeDirectory=mumudvb")
        inject_lines.append("RuntimeDirectoryMode=0755")
    if not has_preserve:
        inject_lines.append("RuntimeDirectoryPreserve=yes")

    lines = unit_content.splitlines()
    out: List[str] = []
    injected = False
    for line in lines:
        out.append(line)
        if not injected and line.strip() == "[Service]":
            out.extend(inject_lines)
            injected = True
    if not injected:
        return MUMUDVB_UNIT_TEMPLATE
    return "\n".join(out).rstrip() + "\n"


def validate_instance_name(instance: str) -> str:
    cleaned = instance.strip()
    if not INSTANCE_RE.match(cleaned):
        raise ValueError(f"Nombre de instancia systemd inválido: {instance!r}")
    return cleaned


def format_unit_name(instance: str) -> str:
    valid = validate_instance_name(instance)
    return settings.MUMUDVB_SERVICE_TEMPLATE.format(instance=valid)


def _build_cmd(cmd: List[str], use_sudo: bool = True) -> List[str]:
    if use_sudo and settings.USE_SUDO and os.geteuid() != 0:
        return ["sudo", "-n"] + cmd
    return cmd


def control_service(instance: str, action: str) -> Tuple[bool, str]:
    """Execute systemctl start/stop/restart/enable/disable on mumudvb@<instance>.service."""
    if action not in ALLOWED_ACTIONS:
        return False, f"Acción no permitida: {action}"
    unit = format_unit_name(instance)
    cmd = _build_cmd(["/bin/systemctl", action, unit], use_sudo=True)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0, check=False)
        if proc.returncode == 0:
            return True, f"Servicio {unit}: acción '{action}' ejecutada correctamente."
        err = (proc.stderr or proc.stdout).strip()
        return False, f"Error en systemctl {action} {unit}: {err or f'código {proc.returncode}'}"
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return False, f"No se pudo invocar systemctl: {exc}"


def get_service_status(instance: str) -> Dict[str, object]:
    """Query active state, enabled state, and main PID for mumudvb@<instance>.service."""
    unit = format_unit_name(instance)
    result: Dict[str, object] = {
        "unit": unit,
        "status": "inactive",
        "enabled": False,
        "main_pid": 0,
    }
    try:
        proc = subprocess.run(
            [
                "/bin/systemctl",
                "show",
                unit,
                "--property=ActiveState,UnitFileState,MainPID,SubState",
                "--no-pager",
            ],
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
            active = props.get("ActiveState", "inactive")
            result["status"] = active
            result["sub_state"] = props.get("SubState", "")
            result["enabled"] = props.get("UnitFileState", "") == "enabled"
            try:
                result["main_pid"] = int(props.get("MainPID", "0"))
            except ValueError:
                result["main_pid"] = 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return result


def parse_log_level(line: str) -> str:
    """Classify a MuMuDVB / journalctl log line into Info, WARN, ERRO, or DEBUG."""
    upper = line.upper()
    if "ERRO:" in upper or "ERROR" in upper or "FATAL" in upper or "CRITICAL" in upper:
        return "ERRO"
    if "WARN:" in upper or "WARNING" in upper:
        return "WARN"
    if "DEB0:" in upper or "DEB1:" in upper or "DEBUG" in upper:
        return "DEBUG"
    return "Info"


def get_journal_logs(
    instance: str,
    lines: int = 200,
    level_filter: Optional[str] = None,
) -> List[Dict[str, str]]:
    """Fetch recent journalctl log entries for a MuMuDVB unit (or openheadend itself)."""
    unit = "openheadend.service" if instance == "openheadend" else format_unit_name(instance)
    cmd = [
        "/bin/journalctl",
        "-u",
        unit,
        "-n",
        str(max(10, min(lines, 2000))),
        "--no-pager",
        "-o",
        "short-iso",
    ]
    entries: List[Dict[str, str]] = []
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=6.0, check=False)
        for raw_line in proc.stdout.splitlines():
            lvl = parse_log_level(raw_line)
            if level_filter and level_filter.upper() != "ALL" and lvl.upper() != level_filter.upper():
                continue
            entries.append({"level": lvl, "line": raw_line})
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        entries.append({"level": "WARN", "line": f"journalctl no disponible: {exc}"})
    return entries


async def stream_journal_logs(
    instance: str,
    tail_lines: int = 100,
) -> AsyncGenerator[Dict[str, str], None]:
    """Stream live journalctl output asynchronously for WebSocket consumption."""
    unit = "openheadend.service" if instance == "openheadend" else format_unit_name(instance)
    cmd = [
        "/bin/journalctl",
        "-u",
        unit,
        "-f",
        "-n",
        str(max(10, min(tail_lines, 500))),
        "--no-pager",
        "-o",
        "short-iso",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except (FileNotFoundError, OSError) as exc:
        yield {"level": "ERRO", "line": f"No se pudo iniciar journalctl: {exc}"}
        return

    try:
        assert proc.stdout is not None
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            yield {"level": parse_log_level(text), "line": text}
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
