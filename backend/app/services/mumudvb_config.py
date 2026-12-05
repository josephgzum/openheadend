"""MuMuDVB 2.1.0 configuration file (.conf) generator, reader, and writer."""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import settings
from app.services.systemd_manager import validate_instance_name

SATELLITE_SYSTEMS = {"DVBS", "DVBS2"}
TERRESTRIAL_SYSTEMS = {"ISDBT", "DVBT", "DVBT2"}
CABLE_SYSTEMS = {"DVBC_ANNEX_A", "DVBC_ANNEX_B", "DVBC_ANNEX_C"}


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _parse_selected_sids(raw: Any) -> List[Dict[str, Any]]:
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return []
    result: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, int):
                result.append({"sid": item})
            elif isinstance(item, dict) and item.get("sid") is not None:
                result.append(item)
            elif hasattr(item, "sid"):
                result.append(
                    {
                        "sid": item.sid,
                        "name": getattr(item, "name", None),
                        "udp_ip": getattr(item, "udp_ip", None),
                        "udp_port": getattr(item, "udp_port", None),
                    }
                )
    return result


def generate_mumudvb_config(mux: Any) -> str:
    """Generate a valid MuMuDVB 2.1.0 configuration file from a Multiplex model or dict."""
    if _get(mux, "raw_override", False) and _get(mux, "raw_config", "").strip():
        return _get(mux, "raw_config").strip() + "\n"

    name = _get(mux, "name", "Unnamed Multiplex")
    instance = _get(mux, "instance_name", f"tuner{_get(mux, 'card', 0)}")
    card = int(_get(mux, "card", 0))
    tuner = int(_get(mux, "tuner", 0))
    delivery_system = str(_get(mux, "delivery_system", "ISDBT")).upper()
    freq = int(_get(mux, "freq", 575143))
    bandwidth = str(_get(mux, "bandwidth", "6MHz") or "6MHz").strip()
    pol = str(_get(mux, "pol", "") or "").strip().lower()
    srate = _get(mux, "srate", None)
    modulation = str(_get(mux, "modulation", "") or "").strip()
    coderate = str(_get(mux, "coderate", "") or "").strip()
    lnb_type = str(_get(mux, "lnb_type", "universal") or "universal").strip().lower()
    lnb_lof1 = _get(mux, "lnb_lof1", None)
    lnb_lof2 = _get(mux, "lnb_lof2", None)
    lnb_slof = _get(mux, "lnb_slof", None)
    diseqc_port = _get(mux, "diseqc_port", None)

    autoconf = str(_get(mux, "autoconfiguration", "full") or "full").strip().lower()
    selected_sids = _parse_selected_sids(_get(mux, "selected_sids", []))

    unicast = bool(_get(mux, "unicast", True))
    ip_http = str(_get(mux, "ip_http", "0.0.0.0") or "0.0.0.0").strip()
    port_http = int(_get(mux, "port_http", 4240))

    multicast_enabled = bool(_get(mux, "multicast_enabled", False))
    autoconf_ip4 = str(_get(mux, "autoconf_ip4", "239.100.%card.%number") or "239.100.%card.%number").strip()
    autoconf_multicast_port = str(_get(mux, "autoconf_multicast_port", "10000+%number") or "10000+%number").strip()
    multicast_auto_join = bool(_get(mux, "multicast_auto_join", False))
    multicast_ttl = int(_get(mux, "multicast_ttl", 2))
    multicast_iface4 = str(_get(mux, "multicast_iface4", "") or "").strip()

    dvr_thread = bool(_get(mux, "dvr_thread", False))
    dvr_buffer_size = int(_get(mux, "dvr_buffer_size", 4096) or 4096)
    dvr_thread_buffer_size = int(_get(mux, "dvr_thread_buffer_size", 5000) or 5000)
    ring_buffer_default_size = int(_get(mux, "ring_buffer_default_size", 524288) or 524288)
    timeout_no_diff = int(_get(mux, "timeout_no_diff", 60) or 60)
    sap = bool(_get(mux, "sap", False))
    rewrite_pat = bool(_get(mux, "rewrite_pat", True))
    rewrite_pmt = bool(_get(mux, "rewrite_pmt", True))
    rewrite_sdt = bool(_get(mux, "rewrite_sdt", True))
    filter_transport_error = bool(_get(mux, "filter_transport_error", False))
    sort_eit = bool(_get(mux, "sort_eit", False))
    scam_support = bool(_get(mux, "scam_support", False))
    decsa_delay = int(_get(mux, "decsa_delay", 500000) or 500000)
    send_delay = int(_get(mux, "send_delay", 1500000) or 1500000)
    dont_send_scrambled = bool(_get(mux, "dont_send_scrambled", False))
    extra_directives = str(_get(mux, "extra_directives", "") or "").strip()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines: List[str] = [
        f"# =============================================================================",
        f"# OpenHeadend - MuMuDVB 2.1.0 Configuration",
        f"# Multiplex : {name}",
        f"# Instance  : {instance} (mumudvb@{instance}.service)",
        f"# Generated : {now_iso}",
        f"# =============================================================================",
        "",
        "# --- Hardware & Tuning ---",
        f"card={card}",
        f"tuner={tuner}",
        f"delivery_system={delivery_system}",
        f"freq={freq}",
    ]

    if delivery_system in TERRESTRIAL_SYSTEMS:
        if bandwidth:
            lines.append(f"bandwidth={bandwidth}")
        if modulation:
            lines.append(f"modulation={modulation}")
        if coderate:
            lines.append(f"coderate={coderate}")
    elif delivery_system in SATELLITE_SYSTEMS:
        if pol:
            lines.append(f"pol={pol}")
        if srate:
            lines.append(f"srate={int(srate)}")
        if modulation:
            lines.append(f"modulation={modulation}")
        if coderate:
            lines.append(f"coderate={coderate}")
        if lnb_type == "cband":
            lines.append("lnb_type=standard")
            lines.append(f"lnb_lof_standard={int(lnb_lof1 or 5150)}")
        elif lnb_type == "standard":
            lines.append("lnb_type=standard")
            if lnb_lof1:
                lines.append(f"lnb_lof_standard={int(lnb_lof1)}")
        else:
            lines.append("lnb_type=universal")
            if lnb_lof1:
                lines.append(f"lnb_lof1={int(lnb_lof1)}")
            if lnb_lof2:
                lines.append(f"lnb_lof2={int(lnb_lof2)}")
            if lnb_slof:
                lines.append(f"lnb_slof={int(lnb_slof)}")
        if diseqc_port:
            lines.append(f"sat_number={int(diseqc_port)}")
            lines.append("switch_type=C")
    elif delivery_system in CABLE_SYSTEMS:
        if srate:
            lines.append(f"srate={int(srate)}")
        if modulation:
            lines.append(f"modulation={modulation}")
        if coderate:
            lines.append(f"coderate={coderate}")

    # Performance & DVB table rewriting (TBS6508 24/7 stability profile)
    lines.extend(
        [
            "",
            "# --- Performance & Transport Stream Integrity (TBS6508 Stable Profile) ---",
            f"dvr_thread={1 if dvr_thread else 0}",
            f"dvr_buffer_size={dvr_buffer_size}",
        ]
    )
    if dvr_thread:
        lines.append(f"dvr_thread_buffer_size={dvr_thread_buffer_size}")
    lines.extend(
        [
            f"ring_buffer_default_size={ring_buffer_default_size}",
            f"timeout_no_diff={timeout_no_diff}",
            f"rewrite_pat={1 if rewrite_pat else 0}",
            f"rewrite_pmt={1 if rewrite_pmt else 0}",
            f"rewrite_sdt={1 if rewrite_sdt else 0}",
            f"filter_transport_error={1 if filter_transport_error else 0}",
            f"sort_eit={1 if sort_eit else 0}",
            "check_status=1",
        ]
    )

    # Softcam / OSCam software descrambling (libdvbcsa)
    if scam_support:
        lines.extend(
            [
                "",
                "# --- Softcam / OSCam Descrambling (scam_support) ---",
                "scam_support=1",
                f"decsa_delay={decsa_delay}",
                f"send_delay={send_delay}",
                f"dont_send_scrambled={1 if dont_send_scrambled else 0}",
            ]
        )
    elif dont_send_scrambled:
        lines.append("dont_send_scrambled=1")

    # HTTP Unicast
    lines.extend(
        [
            "",
            "# --- HTTP Unicast & Monitoring API ---",
            f"unicast={1 if unicast else 0}",
        ]
    )
    if unicast:
        lines.append(f"ip_http={ip_http}")
        lines.append(f"port_http={port_http}")

    # Multicast / UDP Push & SAP
    lines.extend(["", "# --- UDP Push / Multicast Output & SAP ---"])
    if multicast_enabled:
        lines.extend(
            [
                "multicast_ipv4=1",
                "multicast_ipv6=0",
                f"sap={1 if sap else 0}",
                f"multicast_auto_join={1 if multicast_auto_join else 0}",
                f"multicast_ttl={multicast_ttl}",
            ]
        )
        if multicast_iface4:
            lines.append(f"multicast_iface4={multicast_iface4}")
    else:
        lines.extend(
            [
                "multicast_ipv4=0",
                "multicast_ipv6=0",
                f"sap={1 if sap else 0}",
            ]
        )

    # Autoconfiguration & Channel selection
    lines.extend(["", "# --- Channel Discovery / SID Selection ---"])
    if autoconf == "full":
        lines.append("autoconfiguration=full")
        if multicast_enabled:
            lines.append(f"autoconf_ip4={autoconf_ip4}")
            lines.append(f"autoconf_multicast_port={autoconf_multicast_port}")
        if selected_sids:
            sid_tokens = " ".join(str(item["sid"]) for item in selected_sids)
            lines.append(f"autoconf_sid_list={sid_tokens}")
    else:
        # Manual SID list mode using MuMuDVB 2.1.0 autoconf_sid_list or explicit blocks
        has_custom_udp = any(item.get("udp_ip") or item.get("udp_port") for item in selected_sids)
        if selected_sids and has_custom_udp:
            lines.append("autoconfiguration=partial")
            for idx, item in enumerate(selected_sids, start=1):
                lines.append("")
                lines.append(f"# Channel {idx}")
                lines.append("channel_next")
                ch_name = item.get("name") or f"SID_{item['sid']}"
                lines.append(f"name={ch_name}")
                lines.append(f"service_id={item['sid']}")
                if item.get("udp_ip"):
                    lines.append(f"ip={item['udp_ip']}")
                if item.get("udp_port"):
                    lines.append(f"port={int(item['udp_port'])}")
        else:
            lines.append("autoconfiguration=full")
            if multicast_enabled:
                lines.append(f"autoconf_ip4={autoconf_ip4}")
                lines.append(f"autoconf_multicast_port={autoconf_multicast_port}")
            if selected_sids:
                sid_tokens = " ".join(str(item["sid"]) for item in selected_sids)
                lines.append(f"autoconf_sid_list={sid_tokens}")

    if extra_directives:
        lines.extend(["", "# --- Extra Directives ---", extra_directives])

    return "\n".join(lines).rstrip() + "\n"


def get_config_path(instance_name: str) -> Path:
    valid = validate_instance_name(instance_name)
    return Path(settings.MUMUDVB_CONFIG_DIR) / f"{valid}.conf"


def write_mumudvb_config(instance_name: str, content: str) -> Tuple[bool, str, str]:
    """Write .conf file to /etc/mumudvb/configs/<instance>.conf safely."""
    path = get_config_path(instance_name)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return True, str(path), f"Configuración guardada en {path}"
    except PermissionError:
        if settings.USE_SUDO and os.geteuid() != 0:
            mkdir_proc = subprocess.run(
                ["sudo", "-n", "/bin/mkdir", "-p", str(path.parent)],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if mkdir_proc.returncode != 0:
                return False, str(path), f"Error creando directorio {path.parent}: {mkdir_proc.stderr.strip()}"
            tee_proc = subprocess.run(
                ["sudo", "-n", "/usr/bin/tee", str(path)],
                input=content,
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if tee_proc.returncode == 0:
                return True, str(path), f"Configuración guardada (sudo) en {path}"
            return False, str(path), f"Error escribiendo {path}: {tee_proc.stderr.strip()}"
        return False, str(path), f"Sin permisos de escritura en {path}"
    except OSError as exc:
        return False, str(path), f"Error de E/S escribiendo {path}: {exc}"


def read_mumudvb_config(instance_name: str) -> Optional[str]:
    path = get_config_path(instance_name)
    try:
        if path.exists():
            return path.read_text(encoding="utf-8")
    except OSError:
        pass
    return None


def _parse_bool(val: str, default: bool = False) -> bool:
    v = val.strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    return default


def _parse_int(val: str, default: Optional[int] = None) -> Optional[int]:
    try:
        return int(float(val.strip()))
    except (ValueError, TypeError):
        return default


def parse_mumudvb_config(content: str, instance_name: str) -> Dict[str, Any]:
    """Parse an existing MuMuDVB 2.1.0 .conf file into Multiplex field defaults."""
    kv: Dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        # Strip inline comments if any
        val = val.split("#", 1)[0].strip()
        kv[key.strip().lower()] = val

    card = _parse_int(kv.get("card", ""), 0) or 0
    tuner = _parse_int(kv.get("tuner", ""), 0) or 0

    delivery_system = kv.get("delivery_system", "").upper()
    if not delivery_system:
        delivery_system = "DVBS2" if ("pol" in kv or "srate" in kv) else "ISDBT"

    freq_raw = kv.get("freq", "0")
    freq_num = _parse_int(freq_raw, 0) or 0
    # Handle decimal MHz in existing configs (e.g. 575.143 -> 575143 kHz)
    if "." in freq_raw and delivery_system not in SATELLITE_SYSTEMS:
        try:
            freq_num = int(round(float(freq_raw) * 1000))
        except ValueError:
            pass

    bandwidth = kv.get("bandwidth", "6MHz")
    if bandwidth.isdigit():
        bandwidth = f"{bandwidth}MHz"

    unicast = _parse_bool(kv.get("unicast", "0"), False) or ("port_http" in kv)
    port_http = _parse_int(kv.get("port_http", ""), settings.BASE_UNICAST_PORT + card) or (
        settings.BASE_UNICAST_PORT + card
    )
    multicast_enabled = _parse_bool(kv.get("multicast", "0"), False) or _parse_bool(
        kv.get("multicast_ipv4", "0"), False
    )

    selected_sids: List[Dict[str, Any]] = []
    if kv.get("autoconf_sid_list"):
        for tok in kv["autoconf_sid_list"].split():
            sid = _parse_int(tok)
            if sid and sid > 0:
                selected_sids.append({"sid": sid})

    return {
        "name": f"{instance_name} ({delivery_system} {freq_num})",
        "instance_name": instance_name,
        "card": card,
        "tuner": tuner,
        "delivery_system": delivery_system,
        "freq": freq_num if freq_num > 0 else 575143,
        "bandwidth": bandwidth,
        "pol": kv.get("pol", "").lower(),
        "srate": _parse_int(kv.get("srate", "")),
        "modulation": kv.get("modulation", ""),
        "coderate": kv.get("coderate", ""),
        "lnb_type": kv.get("lnb_type", "universal").lower(),
        "lnb_lof1": _parse_int(kv.get("lnb_lof1", kv.get("lnb_lof_standard", ""))),
        "lnb_lof2": _parse_int(kv.get("lnb_lof2", "")),
        "lnb_slof": _parse_int(kv.get("lnb_slof", "")),
        "diseqc_port": _parse_int(kv.get("sat_number", "")),
        "autoconfiguration": "full" if kv.get("autoconfiguration", "full").lower() == "full" else "none",
        "selected_sids": selected_sids,
        "unicast": unicast,
        "ip_http": kv.get("ip_http", "0.0.0.0"),
        "port_http": port_http,
        "multicast_enabled": multicast_enabled,
        "autoconf_ip4": kv.get("autoconf_ip4", "239.100.%card.%number"),
        "autoconf_multicast_port": kv.get("autoconf_multicast_port", "10000+%number"),
        "multicast_auto_join": _parse_bool(kv.get("multicast_auto_join", "0"), False),
        "multicast_ttl": _parse_int(kv.get("multicast_ttl", "2"), 2) or 2,
        "multicast_iface4": kv.get("multicast_iface4", ""),
        "dvr_thread": _parse_bool(kv.get("dvr_thread", "0"), False),
        "dvr_buffer_size": _parse_int(kv.get("dvr_buffer_size", "4096"), 4096) or 4096,
        "dvr_thread_buffer_size": _parse_int(kv.get("dvr_thread_buffer_size", "5000"), 5000) or 5000,
        "ring_buffer_default_size": _parse_int(kv.get("ring_buffer_default_size", "524288"), 524288) or 524288,
        "timeout_no_diff": _parse_int(kv.get("timeout_no_diff", "60"), 60) or 60,
        "sap": _parse_bool(kv.get("sap", "0"), False),
        "rewrite_pat": _parse_bool(kv.get("rewrite_pat", "1"), True),
        "rewrite_pmt": _parse_bool(kv.get("rewrite_pmt", "1"), True),
        "rewrite_sdt": _parse_bool(kv.get("rewrite_sdt", "1"), True),
        "filter_transport_error": _parse_bool(kv.get("filter_transport_error", "0"), False),
        "sort_eit": _parse_bool(kv.get("sort_eit", "0"), False),
        "scam_support": _parse_bool(kv.get("scam_support", "0"), False),
        "decsa_delay": _parse_int(kv.get("decsa_delay", "500000"), 500000) or 500000,
        "send_delay": _parse_int(kv.get("send_delay", "1500000"), 1500000) or 1500000,
        "dont_send_scrambled": _parse_bool(kv.get("dont_send_scrambled", "0"), False),
        "raw_override": True,
        "raw_config": content,
    }


def discover_existing_configs() -> List[Tuple[str, str, Dict[str, Any]]]:
    """Scan /etc/mumudvb/configs/*.conf and return (instance_name, path_str, parsed_dict)."""
    conf_dir = Path(settings.MUMUDVB_CONFIG_DIR)
    found: List[Tuple[str, str, Dict[str, Any]]] = []
    if not conf_dir.exists() or not conf_dir.is_dir():
        return found
    for entry in sorted(conf_dir.glob("*.conf")):
        if not entry.is_file():
            continue
        instance = entry.stem
        try:
            validate_instance_name(instance)
            content = entry.read_text(encoding="utf-8", errors="replace")
            parsed = parse_mumudvb_config(content, instance)
            found.append((instance, str(entry), parsed))
        except (ValueError, OSError):
            continue
    return found
