"""Persistent DVB adapter pinning via Linux sysfs inspection, udev rules, and modprobe.d."""

import os
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from app.config import settings

UDEV_RULES_PATH = "/etc/udev/rules.d/99-openheadend-dvb.rules"
MODPROBE_CONF_PATH = "/etc/modprobe.d/openheadend-dvb.conf"
PCI_SLOT_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F]$")
MAC_RE = re.compile(r"([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})")


def _read_sysfs_text(path: Path) -> str:
    try:
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        pass
    return ""


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def inspect_adapter_hardware_identity(adapter_num: int, sysfs_root: str = "/sys/class/dvb") -> Dict[str, str]:
    """Read Linux sysfs for /dev/dvb/adapterN to extract driver, PCI slot, USB serial, and MAC."""
    info = {
        "driver_name": "",
        "pci_slot": "",
        "usb_serial": "",
        "mac_address": "",
        "vendor_device": "",
    }
    fe_link = Path(sysfs_root) / f"dvb{adapter_num}.frontend0" / "device"
    if not fe_link.exists():
        return info

    try:
        dev_path = fe_link.resolve()
    except OSError:
        return info

    # Walk up parent directories to gather PCI slot / USB serial / driver / vendor:device
    chain = [dev_path] + list(dev_path.parents[:5])
    for node in chain:
        if not info["driver_name"]:
            drv_link = node / "driver"
            if drv_link.exists():
                try:
                    info["driver_name"] = drv_link.resolve().name
                except OSError:
                    pass

        if not info["pci_slot"] and PCI_SLOT_RE.match(node.name):
            info["pci_slot"] = node.name

        if not info["usb_serial"]:
            serial = _read_sysfs_text(node / "serial")
            if serial:
                info["usb_serial"] = serial

        if not info["vendor_device"]:
            v = _read_sysfs_text(node / "vendor").replace("0x", "")
            d = _read_sysfs_text(node / "device").replace("0x", "")
            if v and d:
                info["vendor_device"] = f"{v}:{d}"
            else:
                uv = _read_sysfs_text(node / "idVendor")
                ud = _read_sysfs_text(node / "idProduct")
                if uv and ud:
                    info["vendor_device"] = f"{uv}:{ud}"

        if not info["mac_address"]:
            for mac_file in ("mac", "address", "ieee80211_mac"):
                raw = _read_sysfs_text(node / mac_file)
                m = MAC_RE.search(raw)
                if m:
                    info["mac_address"] = m.group(1).lower()
                    break

    # Also inspect uevent for PCI_SLOT_NAME / DRIVER if still missing
    uevent = _read_sysfs_text(dev_path / "uevent")
    for line in uevent.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "DRIVER" and not info["driver_name"]:
            info["driver_name"] = v.strip()
        elif k == "PCI_SLOT_NAME" and not info["pci_slot"]:
            info["pci_slot"] = v.strip()

    return info


def generate_modprobe_conf(adapters: List[Any]) -> str:
    """Generate /etc/modprobe.d/openheadend-dvb.conf pinning adapter_nr per kernel driver."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines: List[str] = [
        "# =============================================================================",
        f"# OpenHeadend - Persistent DVB Kernel Adapter Ordering ({now_iso})",
        "# Guarantees consistent /dev/dvb/adapterN numbers across reboots.",
        "# =============================================================================",
        "",
    ]

    by_driver: Dict[str, List[int]] = defaultdict(list)
    for adp in sorted(adapters, key=lambda a: int(_get(a, "adapter_num", 0))):
        drv = str(_get(adp, "driver_name", "") or "").strip()
        if not drv:
            continue
        pinned = _get(adp, "pinned_adapter_num", None)
        target_num = int(pinned) if pinned is not None else int(_get(adp, "adapter_num", 0))
        by_driver[drv].append(target_num)

    if not by_driver:
        lines.append("# No se detectaron drivers DVB con metadatos de kernel todavía.")
        return "\n".join(lines) + "\n"

    for drv in sorted(by_driver.keys()):
        nums = ",".join(str(n) for n in by_driver[drv])
        lines.append(f"options {drv} adapter_nr={nums}")

    return "\n".join(lines) + "\n"


def generate_udev_rules(adapters: List[Any]) -> str:
    """Generate /etc/udev/rules.d/99-openheadend-dvb.rules for MAC/PCI/USB pinning & TBS symlinks."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines: List[str] = [
        "# =============================================================================",
        f"# OpenHeadend - Persistent DVB udev Rules ({now_iso})",
        "# - Stable /dev/dvb/by-openheadend/ symlinks by PCI slot / USB serial / MAC",
        "# - Automatic TBS frontend1 satellite symlinks (demux1, dvr1, net1) on boot",
        "# =============================================================================",
        "",
    ]

    has_any = False
    for adp in sorted(adapters, key=lambda a: int(_get(a, "adapter_num", 0))):
        adp_num = int(_get(adp, "adapter_num", 0))
        pinned = _get(adp, "pinned_adapter_num", None)
        target = int(pinned) if pinned is not None else adp_num
        alias = str(_get(adp, "alias", f"Tuner {target}") or f"Tuner {target}").strip()
        pci_slot = str(_get(adp, "pci_slot", "") or "").strip()
        usb_serial = str(_get(adp, "usb_serial", "") or "").strip()
        mac = str(_get(adp, "mac_address", "") or "").strip().lower()
        has_fe1 = bool(_get(adp, "has_frontend1", False))
        persist_sat = bool(_get(adp, "persist_sat_symlinks", False))

        lines.append(f"# adapter{target} ({alias}) | PCI={pci_slot or 'N/A'} | USB={usb_serial or 'N/A'} | MAC={mac or 'N/A'}")

        match_parts = ['SUBSYSTEM=="dvb"', f'KERNEL=="dvb{target}.*"']
        if pci_slot:
            match_parts.append(f'KERNELS=="{pci_slot}"')
        elif usb_serial:
            match_parts.append(f'ATTRS{{serial}}=="{usb_serial}"')

        if mac:
            mac_slug = mac.replace(":", "")
            lines.append(
                ", ".join(match_parts)
                + f', SYMLINK+="dvb/by-mac/{mac_slug}/%E{{DVB_DEVICE_TYPE}}%E{{DVB_DEVICE_NUM}}"'
            )
            has_any = True

        if pci_slot or usb_serial:
            lines.append(
                ", ".join(match_parts)
                + f', SYMLINK+="dvb/by-openheadend/adapter{target}/%E{{DVB_DEVICE_TYPE}}%E{{DVB_DEVICE_NUM}}"'
            )
            has_any = True

        # Persist TBS dual-frontend satellite symlinks automatically on boot
        if has_fe1 and persist_sat:
            sat_match = ['ACTION=="add"', 'SUBSYSTEM=="dvb"', f'KERNEL=="dvb{target}.frontend1"']
            if pci_slot:
                sat_match.append(f'KERNELS=="{pci_slot}"')
            run_cmd = (
                f"/bin/sh -c 'ln -sf /dev/dvb/adapter{target}/demux0 /dev/dvb/adapter{target}/demux1 "
                f"&& ln -sf /dev/dvb/adapter{target}/dvr0 /dev/dvb/adapter{target}/dvr1 "
                f"&& ln -sf /dev/dvb/adapter{target}/net0 /dev/dvb/adapter{target}/net1'"
            )
            lines.append(", ".join(sat_match) + f', RUN+="{run_cmd}"')
            has_any = True

        lines.append("")

    if not has_any:
        lines.append("# Ningún adaptador cuenta aún con atributos PCI/USB/MAC o enlaces satélite activos.")

    return "\n".join(lines).rstrip() + "\n"


def _write_system_file(path_str: str, content: str) -> Tuple[bool, str]:
    path = Path(path_str)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return True, f"Escrito {path_str}"
    except PermissionError:
        if settings.USE_SUDO and os.geteuid() != 0:
            proc = subprocess.run(
                ["sudo", "-n", "/usr/bin/tee", path_str],
                input=content,
                capture_output=True,
                text=True,
                timeout=6.0,
                check=False,
            )
            if proc.returncode == 0:
                return True, f"Escrito {path_str} (sudo)"
            return False, f"Error escribiendo {path_str}: {proc.stderr.strip()}"
        return False, f"Sin permisos para escribir {path_str}"
    except OSError as exc:
        return False, f"Error de E/S en {path_str}: {exc}"


def apply_dvb_persistence_rules(adapters: List[Any]) -> Tuple[bool, str]:
    """Write udev rules + modprobe.d config and reload udev rules."""
    udev_content = generate_udev_rules(adapters)
    modprobe_content = generate_modprobe_conf(adapters)

    ok1, msg1 = _write_system_file(UDEV_RULES_PATH, udev_content)
    if not ok1:
        return False, msg1
    ok2, msg2 = _write_system_file(MODPROBE_CONF_PATH, modprobe_content)
    if not ok2:
        return False, msg2

    cmd = ["/bin/udevadm", "control", "--reload-rules"]
    if settings.USE_SUDO and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=6.0, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass

    return (
        True,
        f"Reglas persistentes aplicadas en {UDEV_RULES_PATH} y {MODPROBE_CONF_PATH} (udev recargado).",
    )
