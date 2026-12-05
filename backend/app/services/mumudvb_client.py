"""Async HTTP client and resilient JSON/M3U parsers for MuMuDVB 2.1.0 APIs."""

import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import settings
from app.schemas import SignalMetrics

# Reference C/N ceiling (dB) per broadcast standard for percentage normalization
CNR_MAX_BY_STANDARD = {
    "ISDBT": 30.0,
    "DVBT": 30.0,
    "DVBT2": 32.0,
    "DVBS": 16.0,
    "DVBS2": 18.0,
    "DVBC_ANNEX_A": 36.0,
}


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, dict) and "value" in val:
        return _to_float(val["value"])
    if isinstance(val, str):
        m = re.search(r"-?\d+(?:\.\d+)?", val)
        if m:
            return float(m.group(0))
    return None


def _to_int(val: Any, default: int = 0) -> int:
    f = _to_float(val)
    return int(round(f)) if f is not None else default


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> int:
    return int(round(max(lo, min(hi, value))))


def parse_signal_power_json(
    payload: Dict[str, Any],
    delivery_system: str = "ISDBT",
) -> SignalMetrics:
    """Normalize MuMuDVB 2.1.0 `/monitor/signal_power.json` across DVBv3 and DVBv5 drivers."""
    if not isinstance(payload, dict):
        return SignalMetrics()

    # Some wrappers nest metrics under {"signal": {...}}
    root = payload.get("signal") if isinstance(payload.get("signal"), dict) else payload
    fe_status = payload.get("frontend_status") if isinstance(payload.get("frontend_status"), dict) else {}

    # 1. Lock / carrier status
    has_lock = bool(
        fe_status.get("has_lock")
        or root.get("has_lock")
        or root.get("locked")
        or payload.get("has_lock")
        or (isinstance(root.get("status"), int) and (root["status"] & 0x10))
    )
    has_signal = bool(fe_status.get("has_signal", root.get("has_signal", has_lock)))
    has_carrier = bool(fe_status.get("has_carrier", root.get("has_carrier", has_lock)))
    has_sync = bool(fe_status.get("has_sync", root.get("has_sync", has_lock)))

    # 2. Signal Strength (dBm and %)
    raw_strength_obj = None
    for key in ("signal_strength", "strength", "strength_dbm", "rf_level", "signal_level", "dvb_strength", "strength_percent"):
        if key in root and root.get(key) is not None:
            raw_strength_obj = root.get(key)
            break
    strength_scale = (
        str(raw_strength_obj.get("scale", "")).lower()
        if isinstance(raw_strength_obj, dict)
        else ""
    )
    raw_strength = _to_float(raw_strength_obj)
    explicit_dbm = _to_float(root.get("strength_dbm", root.get("rf_level", payload.get("strength_dbm"))))

    signal_dbm: Optional[float] = None
    signal_percent = 0

    if explicit_dbm is not None:
        signal_dbm = round(explicit_dbm / 1000.0, 2) if abs(explicit_dbm) > 200 else round(explicit_dbm, 2)
        signal_percent = _clamp((signal_dbm - (-95.0)) / ((-25.0) - (-95.0)) * 100.0)
    elif raw_strength is not None:
        if "dbm" in strength_scale or raw_strength < 0:
            # DVBv5 dBm: either millidecibels (-48500) or dBm (-48.5)
            signal_dbm = round(raw_strength / 1000.0, 2) if raw_strength < -200 else round(raw_strength, 2)
            signal_percent = _clamp((signal_dbm - (-95.0)) / ((-25.0) - (-95.0)) * 100.0)
        elif raw_strength > 100:
            # DVBv3 16-bit unsigned scale (0..65535)
            signal_percent = _clamp((raw_strength / 65535.0) * 100.0)
            # Estimate approximate dBm only if not reported natively
            signal_dbm = round(-95.0 + (signal_percent / 100.0) * 70.0, 1)
        else:
            # Already 0..100%
            signal_percent = _clamp(raw_strength)

    # 3. C/N / SNR (dB and %)
    raw_snr_obj = root.get("snr", root.get("cnr", root.get("snr_db", root.get("cnr_db"))))
    snr_scale = str(raw_snr_obj.get("scale", "")).lower() if isinstance(raw_snr_obj, dict) else ""
    raw_snr = _to_float(raw_snr_obj)
    explicit_snr_db = _to_float(root.get("snr_db", root.get("cnr_db", payload.get("snr_db"))))

    cnr_db: Optional[float] = None
    cnr_percent = 0
    max_cnr = CNR_MAX_BY_STANDARD.get(delivery_system.upper(), 30.0)

    if explicit_snr_db is not None:
        cnr_db = round(explicit_snr_db / 1000.0, 2) if explicit_snr_db > 100 else round(explicit_snr_db, 2)
        cnr_percent = _clamp((cnr_db / max_cnr) * 100.0)
    elif raw_snr is not None:
        if "db" in snr_scale:
            cnr_db = round(raw_snr / 1000.0, 2) if raw_snr > 100 else round(raw_snr, 2)
            cnr_percent = _clamp((cnr_db / max_cnr) * 100.0)
        elif 100 < raw_snr <= 45000:
            # Many DVBv5 drivers (e.g. Si2168 / TBS6508) expose C/N in 0.001 dB (e.g., 24300 = 24.3 dB)
            cnr_db = round(raw_snr / 1000.0, 2)
            cnr_percent = _clamp((cnr_db / max_cnr) * 100.0)
        elif raw_snr > 45000:
            # DVBv3 16-bit relative scale (0..65535)
            cnr_percent = _clamp((raw_snr / 65535.0) * 100.0)
            cnr_db = round((cnr_percent / 100.0) * max_cnr, 2)
        elif 0 < raw_snr <= 45.0:
            # Direct dB value (e.g. 24.5)
            cnr_db = round(raw_snr, 2)
            cnr_percent = _clamp((cnr_db / max_cnr) * 100.0)
        else:
            cnr_percent = _clamp(raw_snr)

    # Infer lock when signal/SNR are healthy and payload didn't include explicit lock flags
    if not has_lock and "has_lock" not in root and "locked" not in root and not fe_status:
        if (cnr_db is not None and cnr_db >= 5.0) or signal_percent >= 20:
            has_lock = True
            has_signal = True

    ber = _to_int(root.get("ber", payload.get("ber", 0)))
    unc = _to_int(root.get("unc", root.get("ub", root.get("uncorrected_blocks", 0))))
    ts_disc = _to_int(
        root.get("ts_discontinuities", payload.get("ts_discontinuities", root.get("cc_errors", 0)))
    )

    return SignalMetrics(
        has_lock=has_lock,
        has_signal=has_signal,
        has_carrier=has_carrier,
        has_sync=has_sync,
        signal_dbm=signal_dbm,
        signal_percent=signal_percent,
        cnr_db=cnr_db,
        cnr_percent=cnr_percent,
        ber=ber,
        unc=unc,
        ts_discontinuities=ts_disc,
    )


def parse_channels_list_json(payload: Any) -> List[Dict[str, Any]]:
    """Normalize MuMuDVB 2.1.0 `/channels_list.json` (array or wrapped dict)."""
    if isinstance(payload, dict):
        raw_channels = payload.get("channels", [])
    elif isinstance(payload, list):
        raw_channels = payload
    else:
        raw_channels = []

    channels: List[Dict[str, Any]] = []
    for idx, ch in enumerate(raw_channels, start=1):
        if not isinstance(ch, dict):
            continue
        sid = _to_int(ch.get("service_id", ch.get("sid", 0)))
        if sid <= 0:
            continue

        # MuMuDVB reports traffic in kB/s (Kilobytes/sec) -> convert to kbps (* 8)
        traffic_kbs = _to_float(ch.get("traffic"))
        bitrate_kbps = _to_float(ch.get("bitrate_kbps"))
        if bitrate_kbps is None:
            bitrate_kbps = round((traffic_kbs or 0.0) * 8.0, 1)

        is_up_raw = ch.get("is_up")
        if is_up_raw is None:
            is_up = str(ch.get("status", "")).lower() in ("streaming", "up", "ok", "on_air")
        else:
            is_up = bool(int(is_up_raw)) if isinstance(is_up_raw, (int, float, str)) else bool(is_up_raw)

        ratio_scrambled = _to_float(ch.get("ratio_scrambled", 0)) or 0.0
        scrambled = bool(ch.get("scrambled", False)) or ratio_scrambled > 10.0

        udp_ip = str(ch.get("ip_multicast") or ch.get("ip") or "").strip()
        if udp_ip in ("0.0.0.0", "::"):
            udp_ip = ""
        udp_port = _to_int(ch.get("port_multicast", ch.get("port", 0)))

        # Normalize PID list from MuMuDVB 2.1.0 (array of dicts OR dict {pmt, pcr, video, audio...})
        raw_pids = ch.get("pids")
        normalized_pids: List[Dict[str, Any]] = []
        if isinstance(raw_pids, list):
            for p in raw_pids:
                if isinstance(p, dict):
                    pid_num = _to_int(p.get("number", p.get("pid", 0)))
                    if pid_num > 0:
                        normalized_pids.append(
                            {
                                "pid": pid_num,
                                "type": str(p.get("type") or p.get("stream_type") or "Unknown"),
                                "language": str(p.get("language") or p.get("lang") or "").strip(),
                            }
                        )
        elif isinstance(raw_pids, dict):
            if raw_pids.get("video"):
                normalized_pids.append({"pid": _to_int(raw_pids["video"]), "type": "Video", "language": ""})
            for aud in raw_pids.get("audio", []) if isinstance(raw_pids.get("audio"), list) else []:
                if isinstance(aud, dict) and aud.get("pid"):
                    normalized_pids.append(
                        {
                            "pid": _to_int(aud["pid"]),
                            "type": str(aud.get("type") or "Audio"),
                            "language": str(aud.get("lang") or aud.get("language") or ""),
                        }
                    )

        pmt_pid = _to_int(ch.get("pmt_pid", raw_pids.get("pmt") if isinstance(raw_pids, dict) else 0))
        pcr_pid = _to_int(ch.get("pcr_pid", raw_pids.get("pcr") if isinstance(raw_pids, dict) else 0))

        channels.append(
            {
                "number": _to_int(ch.get("number", idx), idx),
                "lcn": _to_int(ch.get("lcn")) if ch.get("lcn") is not None else None,
                "name": str(ch.get("name") or f"SID {sid}").strip(),
                "sid": sid,
                "service_type": str(ch.get("service_type") or "Television"),
                "is_up": is_up,
                "scrambled": scrambled,
                "bitrate_kbps": bitrate_kbps,
                "cc_errors": _to_int(ch.get("ts_discontinuities", ch.get("discontinuities", ch.get("cc_errors", 0)))),
                "clients_count": _to_int(ch.get("num_clients", ch.get("clients_count", 0))),
                "udp_ip": udp_ip,
                "udp_port": udp_port if udp_port > 0 else None,
                "unicast_port": _to_int(ch.get("unicast_port", 0)),
                "pmt_pid": pmt_pid if pmt_pid > 0 else None,
                "pcr_pid": pcr_pid if pcr_pid > 0 else None,
                "pids_num": _to_int(ch.get("pids_num", len(normalized_pids))),
                "pids": normalized_pids,
            }
        )
    return channels


def parse_playlist_m3u(content: str) -> List[Dict[str, Any]]:
    """Parse MuMuDVB's `/playlist.m3u` output into channel entries."""
    items: List[Dict[str, Any]] = []
    current_name = ""
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#EXTM3U"):
            continue
        if line.startswith("#EXTINF"):
            current_name = line.split(",", 1)[1].strip() if "," in line else ""
        elif not line.startswith("#"):
            m_sid = re.search(r"/bysid/(\d+)", line)
            sid = int(m_sid.group(1)) if m_sid else 0
            items.append({"name": current_name or f"SID {sid}", "sid": sid, "url": line})
            current_name = ""
    return items


async def fetch_raw_mumudvb_diagnostics(
    port_http: int,
    host: str = "127.0.0.1",
) -> Dict[str, Any]:
    """Fetch raw JSON payloads from MuMuDVB 2.1.0 for deep inspection and RF calibration."""
    base_url = f"http://{host}:{port_http}"
    timeout = httpx.Timeout(settings.MUMUDVB_HTTP_TIMEOUT_SEC)
    raw_signal: Any = None
    raw_channels: Any = None
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            r = await client.get(f"{base_url}/monitor/signal_power.json")
            if r.status_code == 200:
                raw_signal = r.json()
        except Exception as exc:
            raw_signal = {"error": str(exc)}
        try:
            r = await client.get(f"{base_url}/channels_list.json")
            if r.status_code == 200:
                raw_channels = r.json()
        except Exception as exc:
            raw_channels = {"error": str(exc)}
    return {"signal_power_raw": raw_signal, "channels_list_raw": raw_channels}


async def fetch_mumudvb_instance_metrics(
    port_http: int,
    delivery_system: str = "ISDBT",
    host: str = "127.0.0.1",
) -> Tuple[bool, SignalMetrics, List[Dict[str, Any]]]:
    """Poll `/monitor/signal_power.json` and `/channels_list.json` from a local MuMuDVB instance."""
    base_url = f"http://{host}:{port_http}"
    timeout = httpx.Timeout(settings.MUMUDVB_HTTP_TIMEOUT_SEC)

    signal = SignalMetrics()
    channels: List[Dict[str, Any]] = []
    reachable = False

    async with httpx.AsyncClient(timeout=timeout) as client:
        # Fetch signal power JSON
        try:
            sig_resp = await client.get(f"{base_url}/monitor/signal_power.json")
            if sig_resp.status_code == 200:
                reachable = True
                signal = parse_signal_power_json(sig_resp.json(), delivery_system=delivery_system)
        except Exception:
            pass

        # Fetch channels list JSON
        try:
            ch_resp = await client.get(f"{base_url}/channels_list.json")
            if ch_resp.status_code == 200:
                reachable = True
                channels = parse_channels_list_json(ch_resp.json())
        except Exception:
            pass

        # Fallback to playlist.m3u if channels_list.json was empty but instance responded
        if reachable and not channels:
            try:
                m3u_resp = await client.get(f"{base_url}/playlist.m3u")
                if m3u_resp.status_code == 200:
                    for idx, item in enumerate(parse_playlist_m3u(m3u_resp.text), start=1):
                        if item["sid"] > 0:
                            channels.append(
                                {
                                    "number": idx,
                                    "lcn": None,
                                    "name": item["name"],
                                    "sid": item["sid"],
                                    "service_type": "Television",
                                    "is_up": signal.has_lock,
                                    "scrambled": False,
                                    "bitrate_kbps": 0.0,
                                    "cc_errors": 0,
                                    "clients_count": 0,
                                    "udp_ip": "",
                                    "udp_port": None,
                                    "unicast_port": 0,
                                }
                            )
            except Exception:
                pass

    return reachable, signal, channels
