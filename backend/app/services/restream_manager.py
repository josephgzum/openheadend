"""Zero-transcode (-c copy) IP Restream (HTTP/UDP/HLS/RTSP/SRT) and on-demand HLS manager."""

import asyncio
import logging
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

logger = logging.getLogger("openheadend.restream")

BITRATE_RE = re.compile(r"bitrate=\s*(\d+(?:\.\d+)?)\s*kbits/s", re.IGNORECASE)
HLS_ROOT = Path(tempfile.gettempdir()) / "openheadend_hls"
DVB_HLS_IDLE_SECONDS = 45.0


def slugify_stream_name(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "").strip().lower()).strip("-")
    return slug[:64] or "stream"


def detect_ffmpeg_binary() -> Optional[str]:
    return shutil.which("ffmpeg")


def enrich_srt_url(url: str, latency_ms: int = 200, passphrase: str = "") -> str:
    """Ensure libsrt query parameters (latency in microseconds, optional passphrase) are attached."""
    cleaned = (url or "").strip()
    if not cleaned.lower().startswith("srt://"):
        return cleaned
    parsed = urlparse(cleaned)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "latency" not in params and latency_ms > 0:
        params["latency"] = str(int(latency_ms) * 1000)
    if passphrase and "passphrase" not in params:
        params["passphrase"] = passphrase
    return urlunparse(parsed._replace(query=urlencode(params)))


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _build_input_args(
    protocol: str,
    url: str,
    rtsp_transport: str = "tcp",
    srt_latency_ms: int = 200,
    srt_passphrase: str = "",
) -> List[str]:
    proto = (protocol or "http").lower()
    src = url.strip()
    args: List[str] = ["-hide_banner", "-loglevel", "warning", "-stats", "-fflags", "+genpts+discardcorrupt"]

    if proto in ("http", "hls") or src.lower().startswith(("http://", "https://")):
        args.extend(["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"])
    elif proto == "rtsp" or src.lower().startswith("rtsp://"):
        args.extend(["-rtsp_transport", rtsp_transport or "tcp"])
    elif proto == "udp" or src.lower().startswith(("udp://", "rtp://")):
        if "overrun_nonfatal=" not in src:
            sep = "&" if "?" in src else "?"
            src = f"{src}{sep}overrun_nonfatal=1&fifo_size=50000000"
    elif proto == "srt" or src.lower().startswith("srt://"):
        src = enrich_srt_url(src, latency_ms=srt_latency_ms, passphrase=srt_passphrase)

    args.extend(["-i", src])
    return args


def build_ffmpeg_restream_cmd(
    stream: Any,
    hls_dir: Path,
    input_override: Optional[str] = None,
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Build zero-transcoding (-c copy) FFmpeg command for persistent HLS / UDP / SRT outputs."""
    proto = str(_get(stream, "input_protocol", "http"))
    src_url = input_override or str(_get(stream, "input_url", ""))
    rtsp_t = str(_get(stream, "rtsp_transport", "tcp") or "tcp")
    srt_lat = int(_get(stream, "srt_latency_ms", 200) or 200)
    srt_pass = str(_get(stream, "srt_passphrase", "") or "")

    cmd = [ffmpeg_bin] + _build_input_args(proto, src_url, rtsp_t, srt_lat, srt_pass)

    output_hls = bool(_get(stream, "output_hls", True))
    output_udp = bool(_get(stream, "output_udp_enabled", False)) and bool(_get(stream, "output_udp_url", "").strip())
    output_srt = bool(_get(stream, "output_srt_enabled", False)) and bool(_get(stream, "output_srt_url", "").strip())

    if output_hls:
        seg_pattern = str(hls_dir / "seg_%05d.ts")
        playlist_path = str(hls_dir / "index.m3u8")
        cmd.extend(
            [
                "-map", "0:v?",
                "-map", "0:a?",
                "-c", "copy",
                "-f", "hls",
                "-hls_time", "2",
                "-hls_list_size", "5",
                "-hls_flags", "delete_segments+append_list+independent_segments",
                "-hls_segment_filename", seg_pattern,
                playlist_path,
            ]
        )

    if output_udp:
        udp_dest = str(_get(stream, "output_udp_url", "")).strip()
        cmd.extend(["-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "mpegts", udp_dest])

    if output_srt:
        srt_dest = str(_get(stream, "output_srt_url", "")).strip()
        cmd.extend(["-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "mpegts", srt_dest])

    return cmd


def build_ffmpeg_http_pipe_cmd(
    stream: Any,
    input_override: Optional[str] = None,
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Build FFmpeg -c copy MPEG-TS pipe command for live HTTP client streaming."""
    proto = str(_get(stream, "input_protocol", "http"))
    src_url = input_override or str(_get(stream, "input_url", ""))
    rtsp_t = str(_get(stream, "rtsp_transport", "tcp") or "tcp")
    srt_lat = int(_get(stream, "srt_latency_ms", 200) or 200)
    srt_pass = str(_get(stream, "srt_passphrase", "") or "")
    cmd = [ffmpeg_bin] + _build_input_args(proto, src_url, rtsp_t, srt_lat, srt_pass)
    cmd.extend(["-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "mpegts", "pipe:1"])
    return cmd


def build_ffmpeg_dvb_hls_cmd(source_url: str, hls_dir: Path, ffmpeg_bin: str = "ffmpeg") -> List[str]:
    """Build zero-transcode (-c copy) on-demand HLS remuxer for any DVB MuMuDVB HTTP channel."""
    return [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel", "warning",
        "-fflags", "+genpts+discardcorrupt",
        "-i", source_url,
        "-map", "0:v?",
        "-map", "0:a?",
        "-c", "copy",
        "-f", "hls",
        "-hls_time", "2",
        "-hls_list_size", "5",
        "-hls_flags", "delete_segments+append_list+independent_segments",
        "-hls_segment_filename", str(hls_dir / "seg_%05d.ts"),
        str(hls_dir / "index.m3u8"),
    ]


def parse_ffmpeg_bitrate_kbps(line: str) -> Optional[float]:
    m = BITRATE_RE.search(line or "")
    if m:
        try:
            return round(float(m.group(1)), 1)
        except ValueError:
            return None
    return None


@dataclass
class _WorkerState:
    stream_id: int
    status: str = "OFFLINE"  # ON_AIR | TUNING | ERROR | OFFLINE
    pid: int = 0
    bitrate_kbps: float = 0.0
    started_at: float = 0.0
    restarts: int = 0
    last_error: str = ""
    active_url: str = ""
    task: Optional[asyncio.Task] = None
    process: Optional[asyncio.subprocess.Process] = None
    stop_requested: bool = False


@dataclass
class _DvbHlsWorker:
    channel_id: int
    hls_dir: Path
    process: Optional[asyncio.subprocess.Process] = None
    last_access: float = field(default_factory=time.monotonic)


class RestreamManager:
    """Manages persistent NetworkStream FFmpeg processes and on-demand DVB->HLS remuxers."""

    def __init__(self) -> None:
        self._workers: Dict[int, _WorkerState] = {}
        self._dvb_hls: Dict[int, _DvbHlsWorker] = {}
        self._reaper_task: Optional[asyncio.Task] = None
        HLS_ROOT.mkdir(parents=True, exist_ok=True)

    def start_background_reaper(self) -> None:
        if self._reaper_task is None or self._reaper_task.done():
            self._reaper_task = asyncio.create_task(self._dvb_hls_reaper_loop())

    def get_hls_dir(self, stream_id: int) -> Path:
        d = HLS_ROOT / f"net_{stream_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def get_dvb_hls_dir(self, channel_id: int) -> Path:
        d = HLS_ROOT / f"dvb_{channel_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def get_status(self, stream_id: int) -> Dict[str, Any]:
        w = self._workers.get(stream_id)
        if not w:
            return {
                "status": "OFFLINE",
                "pid": 0,
                "bitrate_kbps": 0.0,
                "uptime_seconds": 0,
                "restarts": 0,
                "last_error": "",
            }
        uptime = int(time.monotonic() - w.started_at) if (w.started_at and w.status in ("ON_AIR", "TUNING")) else 0
        return {
            "status": w.status,
            "pid": w.pid,
            "bitrate_kbps": w.bitrate_kbps,
            "uptime_seconds": max(0, uptime),
            "restarts": w.restarts,
            "last_error": w.last_error,
        }

    def _needs_background_worker(self, stream_dict: Dict[str, Any]) -> bool:
        return bool(
            stream_dict.get("output_hls")
            or (stream_dict.get("output_udp_enabled") and stream_dict.get("output_udp_url"))
            or (stream_dict.get("output_srt_enabled") and stream_dict.get("output_srt_url"))
        )

    async def start_stream(self, stream_dict: Dict[str, Any]) -> None:
        sid = int(stream_dict["id"])
        await self.stop_stream(sid)

        if not self._needs_background_worker(stream_dict):
            # HTTP-only passthrough stream: ready immediately without background worker
            w = _WorkerState(stream_id=sid, status="ON_AIR", started_at=time.monotonic())
            self._workers[sid] = w
            return

        ffmpeg_bin = detect_ffmpeg_binary()
        if not ffmpeg_bin:
            self._workers[sid] = _WorkerState(
                stream_id=sid,
                status="ERROR",
                last_error="ffmpeg no está instalado (instale con: sudo apt install -y ffmpeg).",
            )
            return

        w = _WorkerState(stream_id=sid, status="TUNING", started_at=time.monotonic())
        self._workers[sid] = w
        w.task = asyncio.create_task(self._run_worker_loop(w, stream_dict, ffmpeg_bin))

    async def stop_stream(self, stream_id: int) -> None:
        w = self._workers.get(stream_id)
        if not w:
            return
        w.stop_requested = True
        if w.process and w.process.returncode is None:
            try:
                w.process.terminate()
                await asyncio.wait_for(w.process.wait(), timeout=3.0)
            except Exception:
                try:
                    w.process.kill()
                except Exception:
                    pass
        if w.task and not w.task.done():
            w.task.cancel()
            try:
                await w.task
            except asyncio.CancelledError:
                pass
        w.status = "OFFLINE"
        w.pid = 0
        w.bitrate_kbps = 0.0
        self._workers.pop(stream_id, None)

    async def _run_worker_loop(self, w: _WorkerState, stream_dict: Dict[str, Any], ffmpeg_bin: str) -> None:
        hls_dir = self.get_hls_dir(w.stream_id)
        urls = [stream_dict["input_url"]]
        if stream_dict.get("backup_input_url"):
            urls.append(stream_dict["backup_input_url"])
        url_idx = 0

        while not w.stop_requested:
            # Clean stale HLS segments before starting
            for old in hls_dir.glob("*"):
                try:
                    old.unlink()
                except OSError:
                    pass

            current_url = urls[url_idx % len(urls)]
            w.active_url = current_url
            w.status = "TUNING"
            w.started_at = time.monotonic()
            cmd = build_ffmpeg_restream_cmd(stream_dict, hls_dir, input_override=current_url, ffmpeg_bin=ffmpeg_bin)

            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                w.process = proc
                w.pid = proc.pid or 0
                assert proc.stderr is not None

                while True:
                    chunk = await proc.stderr.read(512)
                    if not chunk:
                        break
                    text = chunk.decode("utf-8", errors="replace")
                    br = parse_ffmpeg_bitrate_kbps(text)
                    if br is not None:
                        w.bitrate_kbps = br
                        if br > 0:
                            w.status = "ON_AIR"
                            w.last_error = ""
                    elif "error" in text.lower() or "failed" in text.lower() or "refused" in text.lower():
                        line = text.strip().splitlines()[-1][:220]
                        if line:
                            w.last_error = line

                rc = await proc.wait()
                w.pid = 0
                w.bitrate_kbps = 0.0
                if w.stop_requested:
                    break

                w.status = "ERROR"
                w.restarts += 1
                if not w.last_error:
                    w.last_error = f"ffmpeg terminó con código {rc}"
                # Failover to backup URL on next attempt if available
                url_idx += 1
                await asyncio.sleep(4.0)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                w.status = "ERROR"
                w.last_error = str(exc)
                await asyncio.sleep(5.0)

    async def ensure_dvb_hls(self, channel_id: int, source_url: str) -> Path:
        """Ensure an on-demand zero-CPU FFmpeg HLS remuxer is running for a DVB channel."""
        hls_dir = self.get_dvb_hls_dir(channel_id)
        worker = self._dvb_hls.get(channel_id)
        if worker and worker.process and worker.process.returncode is None:
            worker.last_access = time.monotonic()
            return hls_dir

        ffmpeg_bin = detect_ffmpeg_binary()
        if not ffmpeg_bin:
            raise RuntimeError("ffmpeg no está instalado en el servidor (sudo apt install -y ffmpeg).")

        for old in hls_dir.glob("*"):
            try:
                old.unlink()
            except OSError:
                pass

        cmd = build_ffmpeg_dvb_hls_cmd(source_url, hls_dir, ffmpeg_bin=ffmpeg_bin)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        self._dvb_hls[channel_id] = _DvbHlsWorker(
            channel_id=channel_id,
            hls_dir=hls_dir,
            process=proc,
            last_access=time.monotonic(),
        )

        # Wait up to 7s for index.m3u8 to appear
        playlist = hls_dir / "index.m3u8"
        for _ in range(35):
            if playlist.exists() and playlist.stat().st_size > 20:
                break
            if proc.returncode is not None:
                break
            await asyncio.sleep(0.2)
        return hls_dir

    def touch_dvb_hls(self, channel_id: int) -> None:
        w = self._dvb_hls.get(channel_id)
        if w:
            w.last_access = time.monotonic()

    async def _dvb_hls_reaper_loop(self) -> None:
        while True:
            await asyncio.sleep(10.0)
            now = time.monotonic()
            for ch_id, w in list(self._dvb_hls.items()):
                if (now - w.last_access) > DVB_HLS_IDLE_SECONDS:
                    if w.process and w.process.returncode is None:
                        try:
                            w.process.terminate()
                            await asyncio.wait_for(w.process.wait(), timeout=2.0)
                        except Exception:
                            try:
                                w.process.kill()
                            except Exception:
                                pass
                    self._dvb_hls.pop(ch_id, None)

    async def shutdown_all(self) -> None:
        if self._reaper_task:
            self._reaper_task.cancel()
        for sid in list(self._workers.keys()):
            await self.stop_stream(sid)
        for ch_id, w in list(self._dvb_hls.items()):
            if w.process and w.process.returncode is None:
                try:
                    w.process.terminate()
                except Exception:
                    pass
            self._dvb_hls.pop(ch_id, None)


restream_manager = RestreamManager()
