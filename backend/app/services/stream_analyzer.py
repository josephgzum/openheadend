"""Live DVB stream analyzer (MuMuDVB 2.1.0 PID table + RF diagnostics + optional ffprobe)."""

import asyncio
import json
import shutil
from typing import Any, Dict, List, Optional

from app.services.mumudvb_client import (
    fetch_mumudvb_instance_metrics,
    fetch_raw_mumudvb_diagnostics,
)


def _parse_fps(rate_str: str) -> Optional[float]:
    if not rate_str or rate_str == "0/0":
        return None
    if "/" in rate_str:
        parts = rate_str.split("/", 1)
        try:
            num, den = float(parts[0]), float(parts[1])
            if den > 0:
                return round(num / den, 2)
        except ValueError:
            return None
    try:
        return round(float(rate_str), 2)
    except ValueError:
        return None


def parse_ffprobe_output(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize `ffprobe -print_format json -show_streams -show_format` output."""
    streams = payload.get("streams", []) if isinstance(payload, dict) else []
    fmt = payload.get("format", {}) if isinstance(payload, dict) else {}

    video_streams: List[Dict[str, Any]] = []
    audio_streams: List[Dict[str, Any]] = []
    subtitle_streams: List[Dict[str, Any]] = []

    for st in streams:
        if not isinstance(st, dict):
            continue
        codec_type = str(st.get("codec_type", "")).lower()
        tags = st.get("tags") if isinstance(st.get("tags"), dict) else {}
        lang = str(tags.get("language") or tags.get("LANGUAGE") or "").strip()
        pid_raw = st.get("id")
        pid_int: Optional[int] = None
        if isinstance(pid_raw, str):
            try:
                pid_int = int(pid_raw, 16) if pid_raw.startswith("0x") else int(pid_raw)
            except ValueError:
                pid_int = None
        elif isinstance(pid_raw, int):
            pid_int = pid_raw

        bitrate_bps = st.get("bit_rate")
        bitrate_kbps = round(int(bitrate_bps) / 1000.0, 1) if str(bitrate_bps or "").isdigit() else None

        if codec_type == "video":
            w = st.get("width")
            h = st.get("height")
            video_streams.append(
                {
                    "pid": pid_int,
                    "codec": str(st.get("codec_name") or "").upper(),
                    "profile": str(st.get("profile") or ""),
                    "resolution": f"{w}x{h}" if w and h else "",
                    "width": w,
                    "height": h,
                    "fps": _parse_fps(str(st.get("avg_frame_rate") or st.get("r_frame_rate") or "")),
                    "pix_fmt": str(st.get("pix_fmt") or ""),
                    "aspect_ratio": str(st.get("display_aspect_ratio") or ""),
                    "bitrate_kbps": bitrate_kbps,
                }
            )
        elif codec_type == "audio":
            audio_streams.append(
                {
                    "pid": pid_int,
                    "codec": str(st.get("codec_name") or "").upper(),
                    "language": lang,
                    "channels": st.get("channels"),
                    "channel_layout": str(st.get("channel_layout") or ""),
                    "sample_rate": int(st["sample_rate"]) if str(st.get("sample_rate") or "").isdigit() else None,
                    "bitrate_kbps": bitrate_kbps,
                }
            )
        elif codec_type == "subtitle":
            subtitle_streams.append(
                {
                    "pid": pid_int,
                    "codec": str(st.get("codec_name") or "").upper(),
                    "language": lang,
                }
            )

    fmt_bitrate = fmt.get("bit_rate")
    total_kbps = round(int(fmt_bitrate) / 1000.0, 1) if str(fmt_bitrate or "").isdigit() else None

    return {
        "available": True,
        "format_name": str(fmt.get("format_long_name") or fmt.get("format_name") or "MPEG-TS"),
        "total_bitrate_kbps": total_kbps,
        "video": video_streams,
        "audio": audio_streams,
        "subtitles": subtitle_streams,
    }


async def run_ffprobe_stream(url: str, timeout_sec: float = 7.0) -> Dict[str, Any]:
    """Run ffprobe on a live local MuMuDVB HTTP TS stream with strict timeout."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return {
            "available": False,
            "error": "ffprobe no está instalado en el servidor (instale con: sudo apt install ffmpeg).",
        }

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        "-analyzeduration",
        "3000000",
        "-probesize",
        "3000000",
        url,
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return {
            "available": True,
            "error": f"Tiempo agotado ({int(timeout_sec)}s) esperando paquetes TS desde {url}.",
        }

    if proc.returncode != 0 or not stdout:
        err = stderr.decode("utf-8", errors="replace").strip()
        return {
            "available": True,
            "error": err or f"ffprobe finalizó con código {proc.returncode}.",
        }

    try:
        data = json.loads(stdout.decode("utf-8", errors="replace"))
        return parse_ffprobe_output(data)
    except json.JSONDecodeError as exc:
        return {"available": True, "error": f"Salida JSON inválida de ffprobe: {exc}"}


async def analyze_channel_stream(
    port_http: int,
    delivery_system: str,
    sid: int,
    run_probe: bool = False,
) -> Dict[str, Any]:
    """Build complete Astra-style analysis snapshot for a single channel SID."""
    reachable, signal, channels = await fetch_mumudvb_instance_metrics(
        port_http=port_http,
        delivery_system=delivery_system,
    )
    diagnostics = await fetch_raw_mumudvb_diagnostics(port_http=port_http)

    ch_info = next((c for c in channels if c["sid"] == sid), None)
    pid_rows: List[Dict[str, Any]] = []
    if ch_info:
        if ch_info.get("pmt_pid"):
            pid_rows.append(
                {
                    "pid": ch_info["pmt_pid"],
                    "hex": f"0x{ch_info['pmt_pid']:04x}",
                    "type": "PMT",
                    "language": "",
                }
            )
        if ch_info.get("pcr_pid"):
            pid_rows.append(
                {
                    "pid": ch_info["pcr_pid"],
                    "hex": f"0x{ch_info['pcr_pid']:04x}",
                    "type": "PCR",
                    "language": "",
                }
            )
        seen = {(r["pid"], r["type"]) for r in pid_rows}
        for p in ch_info.get("pids", []):
            key = (p["pid"], p["type"])
            if key in seen:
                continue
            seen.add(key)
            pid_rows.append(
                {
                    "pid": p["pid"],
                    "hex": f"0x{p['pid']:04x}",
                    "type": p["type"],
                    "language": p.get("language", ""),
                }
            )

    ffprobe_data: Optional[Dict[str, Any]] = None
    if run_probe and reachable:
        ffprobe_data = await run_ffprobe_stream(f"http://127.0.0.1:{port_http}/bysid/{sid}")

    return {
        "reachable": reachable,
        "sid": sid,
        "channel": ch_info,
        "signal": signal.model_dump(),
        "pids": pid_rows,
        "ffprobe": ffprobe_data,
        "raw_signal_json": diagnostics.get("signal_power_raw"),
    }
