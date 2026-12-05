"""DVB hardware discovery, TBS frontend1 symlink helper, and tuner busy checks."""

import os
import re
import socket
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.config import settings

STANDARD_ALIASES = {
    "DVBT": "DVBT",
    "DVB-T": "DVBT",
    "DVBT2": "DVBT2",
    "DVB-T2": "DVBT2",
    "ISDBT": "ISDBT",
    "ISDB-T": "ISDBT",
    "DVBS": "DVBS",
    "DVB-S": "DVBS",
    "DVBS2": "DVBS2",
    "DVB-S2": "DVBS2",
    "DVBC/ANNEX_A": "DVBC_ANNEX_A",
    "DVBC_ANNEX_A": "DVBC_ANNEX_A",
    "DVBC/ANNEX_B": "DVBC_ANNEX_B",
    "DVBC/ANNEX_C": "DVBC_ANNEX_C",
    "DVB-C": "DVBC_ANNEX_A",
    "ATSC": "ATSC",
}


@dataclass
class DetectedAdapter:
    adapter_num: int
    hardware_name: str = "DVB Adapter"
    frontend0_name: str = ""
    frontend1_name: str = ""
    has_frontend1: bool = False
    sat_symlinks_ready: bool = False
    supported_standards: List[str] = field(default_factory=list)
    frontend_standards: Dict[int, List[str]] = field(default_factory=dict)


def _run_cmd(cmd: List[str], timeout: float = 8.0, use_sudo: bool = False) -> Tuple[int, str, str]:
    full_cmd = cmd
    if use_sudo and settings.USE_SUDO and os.geteuid() != 0:
        full_cmd = ["sudo", "-n"] + cmd
    try:
        proc = subprocess.run(
            full_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return 127, "", str(exc)


def _normalize_standard(token: str) -> Optional[str]:
    cleaned = token.strip().strip(",;[]()").upper()
    return STANDARD_ALIASES.get(cleaned)


def parse_mumudvb_list_output(output: str) -> Dict[int, DetectedAdapter]:
    """Parse `mumudvb -l` output into adapter metadata keyed by adapter_num."""
    adapters: Dict[int, DetectedAdapter] = {}
    current_card: Optional[int] = None
    current_fe: Optional[int] = None

    card_re = re.compile(
        r"(?:Card|Adapter)\s+(\d+)(?:\s*,\s*tuner\s+(\d+))?\s*[-:]?\s*(.*)",
        re.IGNORECASE,
    )
    fe_re = re.compile(
        r"Frontend\s+(\d+)\s*(?:[:\-]|\()\s*(.+?)\)?$",
        re.IGNORECASE,
    )
    sys_re = re.compile(r"Delivery\s+systems?\s*:\s*(.+)", re.IGNORECASE)

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("="):
            continue

        # Check card header
        m_card = card_re.match(line)
        if m_card and ("/dev/dvb/adapter" in line or "card" in line.lower()):
            card_num = int(m_card.group(1))
            current_card = card_num
            current_fe = int(m_card.group(2)) if m_card.group(2) is not None else None
            if card_num not in adapters:
                adapters[card_num] = DetectedAdapter(adapter_num=card_num)

            rest = m_card.group(3).strip()
            # Inline format: "Card 0, tuner 0 - /dev/dvb/adapter0/frontend0 : TurboSight TBS 6508"
            if ":" in rest:
                desc = rest.split(":", 1)[1].strip()
                if desc:
                    if current_fe == 1:
                        adapters[card_num].frontend1_name = desc
                        adapters[card_num].has_frontend1 = True
                    else:
                        adapters[card_num].frontend0_name = desc
                        if adapters[card_num].hardware_name == "DVB Adapter":
                            adapters[card_num].hardware_name = desc
            continue

        if current_card is None:
            continue

        m_fe = fe_re.match(line)
        if m_fe:
            fe_num = int(m_fe.group(1))
            fe_name = m_fe.group(2).strip()
            current_fe = fe_num
            adp = adapters[current_card]
            if fe_num == 0:
                adp.frontend0_name = fe_name
                adp.hardware_name = fe_name
            elif fe_num == 1:
                adp.frontend1_name = fe_name
                adp.has_frontend1 = True
                if adp.hardware_name == "DVB Adapter":
                    adp.hardware_name = fe_name
            continue

        m_sys = sys_re.search(line)
        if m_sys:
            adp = adapters[current_card]
            fe_idx = current_fe if current_fe is not None else 0
            found: List[str] = []
            for tok in re.split(r"[\s,]+", m_sys.group(1)):
                norm = _normalize_standard(tok)
                if norm and norm not in found:
                    found.append(norm)
            if found:
                adp.frontend_standards.setdefault(fe_idx, [])
                for std in found:
                    if std not in adp.frontend_standards[fe_idx]:
                        adp.frontend_standards[fe_idx].append(std)
                    if std not in adp.supported_standards:
                        adp.supported_standards.append(std)

    return adapters


def parse_dvb_fe_tool_output(output: str) -> Tuple[str, List[str]]:
    """Parse `dvb-fe-tool -a N -f M` output to extract frontend name and delivery systems."""
    fe_name = ""
    standards: List[str] = []

    dev_re = re.compile(r"^Device\s+(.+?)\s*\(", re.IGNORECASE)
    in_systems = False

    for raw_line in output.splitlines():
        line = raw_line.strip()
        m_dev = dev_re.match(line)
        if m_dev:
            fe_name = m_dev.group(1).strip()
            continue
        if "Supported delivery systems" in line:
            in_systems = True
            after = line.split(":", 1)[1] if ":" in line else ""
            for tok in re.split(r"[\s,]+", after):
                norm = _normalize_standard(tok)
                if norm and norm not in standards:
                    standards.append(norm)
            continue
        if in_systems:
            if not line or ":" in line:
                in_systems = False
                continue
            for tok in re.split(r"[\s,]+", line):
                norm = _normalize_standard(tok)
                if norm and norm not in standards:
                    standards.append(norm)

    return fe_name, standards


def _check_sat_symlinks(adapter_path: Path) -> bool:
    """Return True if demux1, dvr1, and net1 exist inside /dev/dvb/adapterN."""
    return all((adapter_path / name).exists() for name in ("demux1", "dvr1", "net1"))


def discover_adapters() -> List[DetectedAdapter]:
    """Discover physical DVB adapters using /dev/dvb, mumudvb -l, and dvb-fe-tool."""
    detected: Dict[int, DetectedAdapter] = {}

    # 1. Query mumudvb -l
    if Path(settings.MUMUDVB_BIN).exists():
        rc, stdout, stderr = _run_cmd([settings.MUMUDVB_BIN, "-l"], timeout=6.0)
        combined = f"{stdout}\n{stderr}"
        if rc == 0 or "adapter" in combined.lower() or "card" in combined.lower():
            detected.update(parse_mumudvb_list_output(combined))

    # 2. Scan /dev/dvb/adapter*
    dvb_root = Path(settings.DVB_DEV_DIR)
    if dvb_root.exists() and dvb_root.is_dir():
        for entry in sorted(dvb_root.iterdir()):
            m = re.match(r"^adapter(\d+)$", entry.name)
            if not m or not entry.is_dir():
                continue
            adp_num = int(m.group(1))
            adp = detected.setdefault(adp_num, DetectedAdapter(adapter_num=adp_num))
            has_fe1 = (entry / "frontend1").exists()
            adp.has_frontend1 = has_fe1
            adp.sat_symlinks_ready = _check_sat_symlinks(entry) if has_fe1 else False

            # 3. Enrich with dvb-fe-tool when names or standards are missing
            if Path(settings.DVB_FE_TOOL_BIN).exists():
                for fe_num in ([0, 1] if has_fe1 else [0]):
                    if not (entry / f"frontend{fe_num}").exists():
                        continue
                    needs_query = (
                        (fe_num == 0 and not adp.frontend0_name)
                        or (fe_num == 1 and not adp.frontend1_name)
                        or not adp.frontend_standards.get(fe_num)
                    )
                    if not needs_query:
                        continue
                    rc, out, err = _run_cmd(
                        [settings.DVB_FE_TOOL_BIN, "-a", str(adp_num), "-f", str(fe_num)],
                        timeout=4.0,
                    )
                    if rc == 0 or "Device" in out:
                        fe_name, stds = parse_dvb_fe_tool_output(out or err)
                        if fe_name:
                            if fe_num == 0:
                                adp.frontend0_name = fe_name
                                adp.hardware_name = fe_name
                            else:
                                adp.frontend1_name = fe_name
                                if adp.hardware_name == "DVB Adapter":
                                    adp.hardware_name = fe_name
                        if stds:
                            adp.frontend_standards[fe_num] = stds
                            for s in stds:
                                if s not in adp.supported_standards:
                                    adp.supported_standards.append(s)

            # Sensible default standards if frontend names mention TBS6508 / standards
            if not adp.supported_standards:
                adp.supported_standards = ["ISDBT", "DVBT", "DVBT2", "DVBC_ANNEX_A"]
                if adp.has_frontend1:
                    adp.supported_standards.extend(["DVBS", "DVBS2"])

    return [detected[k] for k in sorted(detected.keys())]


def create_tbs_satellite_symlinks(adapter_num: int) -> Tuple[bool, str]:
    """Create demux1, dvr1, net1 symlinks pointing to *0 for TBS dual-frontend cards."""
    adapter_dir = Path(settings.DVB_DEV_DIR) / f"adapter{adapter_num}"
    if not adapter_dir.exists():
        return False, f"El dispositivo {adapter_dir} no existe en el sistema."
    if not (adapter_dir / "frontend1").exists():
        return False, f"{adapter_dir}/frontend1 no fue detectado; este adaptador no requiere enlaces satélite."

    targets = [("demux0", "demux1"), ("dvr0", "dvr1"), ("net0", "net1")]
    for src, dst in targets:
        src_path = adapter_dir / src
        dst_path = adapter_dir / dst
        if not src_path.exists():
            return False, f"No se encontró el nodo base {src_path}."
        rc, _out, err = _run_cmd(
            ["/bin/ln", "-sf", str(src_path), str(dst_path)],
            timeout=5.0,
            use_sudo=True,
        )
        if rc != 0:
            return False, f"Error creando enlace {dst_path}: {err.strip() or f'exit {rc}'}"

    return True, f"Enlaces simbólicos demux1, dvr1 y net1 creados correctamente en {adapter_dir}."


def check_adapter_busy(adapter_num: int, frontend_num: int = 0) -> Dict[str, object]:
    """Check with `fuser` whether any process is holding the DVB frontend/demux/dvr."""
    adapter_dir = Path(settings.DVB_DEV_DIR) / f"adapter{adapter_num}"
    nodes = [
        adapter_dir / f"frontend{frontend_num}",
        adapter_dir / f"demux{frontend_num}",
        adapter_dir / f"dvr{frontend_num}",
    ]
    existing_nodes = [str(n) for n in nodes if n.exists()]
    if not existing_nodes:
        return {"busy": False, "pids": [], "processes": []}

    pids: List[int] = []
    if Path(settings.FUSER_BIN).exists():
        rc, out, _err = _run_cmd([settings.FUSER_BIN] + existing_nodes, timeout=3.0, use_sudo=True)
        # fuser prints PIDs on stdout (return code 0 means at least one process found)
        if rc == 0 and out.strip():
            for tok in re.findall(r"\b(\d+)\b", out):
                pid = int(tok)
                if pid not in pids:
                    pids.append(pid)

    processes: List[str] = []
    for pid in pids:
        cmdline_path = Path(f"/proc/{pid}/cmdline")
        try:
            raw = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="ignore").strip()
            if raw:
                processes.append(raw)
        except OSError:
            processes.append(f"PID {pid}")

    return {"busy": len(pids) > 0, "pids": pids, "processes": processes}


def get_primary_server_ip() -> str:
    """Return the server's primary LAN IPv4 address (for M3U and HTTP URL generation)."""
    env_ip = os.getenv("OPENHEADEND_PUBLIC_IP")
    if env_ip:
        return env_ip.strip()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"
