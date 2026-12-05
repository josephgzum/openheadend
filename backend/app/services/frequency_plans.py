"""Predefined DVB / ISDB-T frequency plans and dvbv5-scan initial table builder."""

from typing import Any, Dict, List, Optional, Tuple


def build_isdbt_peru_latam_entries(ch_start: int = 14, ch_end: int = 51) -> List[Dict[str, Any]]:
    """ISDB-Tb (Peru / Latin America) 6 MHz UHF plan: CH14 (473.143 MHz) to CH51 (695.143 MHz)."""
    start = max(14, min(ch_start, 69))
    end = max(start, min(ch_end, 69))
    entries = []
    for ch in range(start, end + 1):
        freq_khz = 473143 + (ch - 14) * 6000
        entries.append(
            {
                "label": f"CH{ch}",
                "channel": ch,
                "delivery_system": "ISDBT",
                "frequency_hz": freq_khz * 1000,
                "bandwidth_hz": 6000000,
            }
        )
    return entries


def build_dvbt_6mhz_entries(ch_start: int = 14, ch_end: int = 51) -> List[Dict[str, Any]]:
    """DVB-T/T2 6 MHz plan (Latin America / Americas UHF)."""
    start = max(14, min(ch_start, 69))
    end = max(start, min(ch_end, 69))
    entries = []
    for ch in range(start, end + 1):
        freq_khz = 473000 + (ch - 14) * 6000
        entries.append(
            {
                "label": f"CH{ch}",
                "channel": ch,
                "delivery_system": "DVBT",
                "frequency_hz": freq_khz * 1000,
                "bandwidth_hz": 6000000,
            }
        )
    return entries


def build_dvbt_7mhz_entries() -> List[Dict[str, Any]]:
    """DVB-T 7 MHz VHF Band III (CH5-CH12)."""
    entries = []
    for ch in range(5, 13):
        freq_khz = 177500 + (ch - 5) * 7000
        entries.append(
            {
                "label": f"VHF CH{ch}",
                "channel": ch,
                "delivery_system": "DVBT",
                "frequency_hz": freq_khz * 1000,
                "bandwidth_hz": 7000000,
            }
        )
    return entries


def build_dvbt_8mhz_entries(
    delivery_system: str = "DVBT",
    ch_start: int = 21,
    ch_end: int = 60,
) -> List[Dict[str, Any]]:
    """DVB-T / DVB-T2 8 MHz plan (Europe / Colombia / International UHF CH21-CH60)."""
    start = max(21, min(ch_start, 69))
    end = max(start, min(ch_end, 69))
    entries = []
    for ch in range(start, end + 1):
        freq_khz = 474000 + (ch - 21) * 8000
        entries.append(
            {
                "label": f"CH{ch}",
                "channel": ch,
                "delivery_system": delivery_system,
                "frequency_hz": freq_khz * 1000,
                "bandwidth_hz": 8000000,
            }
        )
    return entries


PREDEFINED_PLANS: List[Dict[str, Any]] = [
    {
        "id": "isdbt_peru_latam",
        "name": "ISDB-T Perú / Latinoamérica (6 MHz)",
        "description": "Canales UHF 14 al 51 (473.143 MHz – 695.143 MHz, paso 6 MHz + offset 143 kHz)",
        "delivery_system": "ISDBT",
        "bandwidth_mhz": 6,
        "default_start": 14,
        "default_end": 51,
        "category": "terrestrial",
    },
    {
        "id": "dvbt_6mhz",
        "name": "DVB-T / T2 Latinoamérica (6 MHz)",
        "description": "Canales UHF 14 al 51 (473.000 MHz – 695.000 MHz, 6 MHz)",
        "delivery_system": "DVBT2",
        "bandwidth_mhz": 6,
        "default_start": 14,
        "default_end": 51,
        "category": "terrestrial",
    },
    {
        "id": "dvbt_7mhz",
        "name": "DVB-T Banda VHF III (7 MHz)",
        "description": "Canales VHF 5 al 12 (177.500 MHz – 226.500 MHz, 7 MHz)",
        "delivery_system": "DVBT",
        "bandwidth_mhz": 7,
        "default_start": 5,
        "default_end": 12,
        "category": "terrestrial",
    },
    {
        "id": "dvbt_8mhz",
        "name": "DVB-T Europa / Internacional (8 MHz)",
        "description": "Canales UHF 21 al 60 (474.000 MHz – 786.000 MHz, 8 MHz)",
        "delivery_system": "DVBT",
        "bandwidth_mhz": 8,
        "default_start": 21,
        "default_end": 60,
        "category": "terrestrial",
    },
    {
        "id": "dvbt2_8mhz",
        "name": "DVB-T2 Europa / Internacional (8 MHz)",
        "description": "Canales UHF 21 al 60 en modo DVB-T2 (474.000 MHz – 786.000 MHz, 8 MHz)",
        "delivery_system": "DVBT2",
        "bandwidth_mhz": 8,
        "default_start": 21,
        "default_end": 60,
        "category": "terrestrial",
    },
    {
        "id": "dvbs_manual",
        "name": "Satélite DVB-S / DVB-S2 (Manual)",
        "description": "Escaneo de transpondedor satelital con Frecuencia (MHz), Polaridad, Symbol Rate, LNB y DiSEqC",
        "delivery_system": "DVBS2",
        "category": "satellite",
    },
    {
        "id": "single_freq",
        "name": "Frecuencia Única Manual",
        "description": "Escanea una sola frecuencia terrestre o cable (ej. 575143 kHz para CH31 ISDB-T)",
        "delivery_system": "ISDBT",
        "category": "manual",
    },
]


POL_MAP = {
    "H": "HORIZONTAL",
    "V": "VERTICAL",
    "L": "LEFT",
    "R": "RIGHT",
}


def build_dvbv5_initial_file(
    plan_id: str,
    delivery_system: Optional[str] = None,
    freq_khz: Optional[int] = None,
    bandwidth_mhz: int = 6,
    channel_start: Optional[int] = None,
    channel_end: Optional[int] = None,
    sat_freq_mhz: Optional[int] = None,
    polarization: str = "H",
    symbol_rate_ksps: Optional[int] = None,
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """Generate a DVBv5 initial scan file and return (file_content, resolved_delivery_system, entries)."""
    entries: List[Dict[str, Any]] = []

    if plan_id == "isdbt_peru_latam":
        ds = "ISDBT"
        entries = build_isdbt_peru_latam_entries(channel_start or 14, channel_end or 51)
    elif plan_id == "dvbt_6mhz":
        ds = (delivery_system or "DVBT2").upper()
        entries = build_dvbt_6mhz_entries(channel_start or 14, channel_end or 51)
        for e in entries:
            e["delivery_system"] = ds
    elif plan_id == "dvbt_7mhz":
        ds = (delivery_system or "DVBT").upper()
        entries = build_dvbt_7mhz_entries()
        for e in entries:
            e["delivery_system"] = ds
    elif plan_id == "dvbt_8mhz":
        ds = (delivery_system or "DVBT").upper()
        entries = build_dvbt_8mhz_entries(ds, channel_start or 21, channel_end or 60)
    elif plan_id == "dvbt2_8mhz":
        ds = "DVBT2"
        entries = build_dvbt_8mhz_entries("DVBT2", channel_start or 21, channel_end or 60)
    elif plan_id == "dvbs_manual":
        ds = (delivery_system or "DVBS2").upper()
        if not sat_freq_mhz or not symbol_rate_ksps:
            raise ValueError("Para escaneo satelital debe indicar sat_freq_mhz y symbol_rate_ksps.")
        pol_full = POL_MAP.get((polarization or "H").upper(), "HORIZONTAL")
        entries = [
            {
                "label": f"{sat_freq_mhz}{polarization.upper()}",
                "delivery_system": ds,
                "frequency_hz": int(sat_freq_mhz) * 1000,  # dvbv5-scan satellite frequencies are in kHz!
                "polarization": pol_full,
                "symbol_rate": int(symbol_rate_ksps) * 1000,
            }
        ]
    elif plan_id == "single_freq":
        ds = (delivery_system or "ISDBT").upper()
        if not freq_khz:
            raise ValueError("Debe indicar freq_khz para escaneo de frecuencia única.")
        entry: Dict[str, Any] = {
            "label": f"{freq_khz} kHz",
            "delivery_system": ds,
            "frequency_hz": int(freq_khz) * 1000,
            "bandwidth_hz": int(bandwidth_mhz or 6) * 1000000,
        }
        if ds.startswith("DVBC") and symbol_rate_ksps:
            entry["symbol_rate"] = int(symbol_rate_ksps) * 1000
        entries = [entry]
    else:
        raise ValueError(f"Plan de frecuencias desconocido: {plan_id}")

    lines: List[str] = [f"# OpenHeadend generated dvbv5-scan table ({plan_id})"]
    for item in entries:
        lines.append(f"[{item['label']}]")
        lines.append(f"\tDELIVERY_SYSTEM = {item['delivery_system']}")
        lines.append(f"\tFREQUENCY = {item['frequency_hz']}")
        if item["delivery_system"] in ("DVBS", "DVBS2"):
            lines.append(f"\tPOLARIZATION = {item['polarization']}")
            lines.append(f"\tSYMBOL_RATE = {item['symbol_rate']}")
            lines.append("\tINNER_FEC = AUTO")
            lines.append("\tINVERSION = AUTO")
        elif item["delivery_system"].startswith("DVBC"):
            if item.get("symbol_rate"):
                lines.append(f"\tSYMBOL_RATE = {item['symbol_rate']}")
            lines.append("\tINVERSION = AUTO")
            lines.append("\tMODULATION = QAM/AUTO")
        else:
            if item.get("bandwidth_hz"):
                lines.append(f"\tBANDWIDTH_HZ = {item['bandwidth_hz']}")
            if item["delivery_system"] == "ISDBT":
                lines.append("\tINVERSION = AUTO")
                lines.append("\tGUARD_INTERVAL = AUTO")
        lines.append("")

    return "\n".join(lines), ds, entries


def frequency_to_isdbt_channel(freq_hz: int) -> str:
    """Map an ISDB-T frequency in Hz to its UHF channel label (e.g. 575143000 -> CH31)."""
    freq_khz = round(freq_hz / 1000)
    offset = freq_khz - 473143
    if offset >= 0 and abs(offset % 6000) <= 200:
        ch = 14 + round(offset / 6000)
        if 14 <= ch <= 69:
            return f"CH{ch}"
    return f"{freq_khz} kHz"
