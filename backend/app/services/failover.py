"""Multi-source priority MPEG-TS failover (HTTP/UDP/SRT/RTSP/HLS), hysteresis return, and On-Demand tuners."""

import asyncio
import ipaddress
import json
import logging
import shutil
import socket
import struct
import time
from typing import AsyncGenerator, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.services.systemd_manager import control_service, get_service_status

logger = logging.getLogger("openheadend.failover")


def resolve_backup_urls(backup_urls_raw: Optional[str], legacy_backup_url: str = "") -> List[str]:
    """Parse JSON list of prioritized backup URLs and merge legacy single backup_url without duplicates."""
    result: List[str] = []
    if backup_urls_raw:
        try:
            parsed = json.loads(backup_urls_raw) if isinstance(backup_urls_raw, str) else backup_urls_raw
            if isinstance(parsed, list):
                for item in parsed:
                    u = str(item or "").strip()
                    if u and u not in result:
                        result.append(u)
        except json.JSONDecodeError:
            pass
    legacy = (legacy_backup_url or "").strip()
    if legacy and legacy not in result:
        result.insert(0, legacy)
    return result


class HysteresisGuard:
    """Tracks continuous primary health duration before permitting automatic failback."""

    def __init__(self, return_delay_sec: float = 30.0) -> None:
        self.return_delay_sec = max(1.0, float(return_delay_sec))
        self._healthy_since: Optional[float] = None

    def update(self, primary_healthy: bool, now: Optional[float] = None) -> bool:
        ts = now if now is not None else time.monotonic()
        if not primary_healthy:
            self._healthy_since = None
            return False
        if self._healthy_since is None:
            self._healthy_since = ts
            return False
        return (ts - self._healthy_since) >= self.return_delay_sec

    def reset(self) -> None:
        self._healthy_since = None


class FailoverTracker:
    """Tracks active source label (`primary`, `backup_1`, `backup_2`, ...) per channel."""

    def __init__(self) -> None:
        self._active_source: Dict[int, str] = {}
        self._switch_counts: Dict[int, int] = {}

    def set_source(self, channel_id: int, source: str) -> None:
        prev = self._active_source.get(channel_id, "primary")
        if prev != source:
            self._switch_counts[channel_id] = self._switch_counts.get(channel_id, 0) + 1
        self._active_source[channel_id] = source

    def get_source(self, channel_id: int) -> str:
        return self._active_source.get(channel_id, "primary")

    def get_switches(self, channel_id: int) -> int:
        return self._switch_counts.get(channel_id, 0)

    def clear(self, channel_id: int) -> None:
        self._active_source.pop(channel_id, None)


class OnDemandTunerManager:
    """Starts `on_demand` MuMuDVB tuners when viewers connect and stops them after idle timeout."""

    def __init__(self) -> None:
        self._active_clients: Dict[str, int] = {}
        self._idle_tasks: Dict[str, asyncio.Task] = {}

    async def acquire(self, instance_name: str, port_http: int, on_demand: bool) -> None:
        self._active_clients[instance_name] = self._active_clients.get(instance_name, 0) + 1
        idle_task = self._idle_tasks.pop(instance_name, None)
        if idle_task and not idle_task.done():
            idle_task.cancel()

        if not on_demand:
            return

        svc = await asyncio.to_thread(get_service_status, instance_name)
        if svc.get("status") != "active":
            logger.info("[ON-DEMAND] Iniciando mumudvb@%s por conexión de cliente.", instance_name)
            await asyncio.to_thread(control_service, instance_name, "start")
            # Wait up to 8 seconds for MuMuDVB HTTP server to come up
            timeout = httpx.Timeout(1.2)
            async with httpx.AsyncClient(timeout=timeout) as client:
                for _ in range(16):
                    try:
                        r = await client.get(f"http://127.0.0.1:{port_http}/channels_list.json")
                        if r.status_code == 200:
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.5)

    def release(self, instance_name: str, on_demand: bool, idle_seconds: int = 60) -> None:
        current = max(0, self._active_clients.get(instance_name, 1) - 1)
        self._active_clients[instance_name] = current
        if not on_demand or current > 0:
            return

        existing = self._idle_tasks.pop(instance_name, None)
        if existing and not existing.done():
            existing.cancel()

        async def _stop_after_idle() -> None:
            try:
                await asyncio.sleep(max(15, int(idle_seconds)))
                if self._active_clients.get(instance_name, 0) == 0:
                    logger.info(
                        "[ON-DEMAND] Deteniendo mumudvb@%s tras %ss sin clientes.",
                        instance_name,
                        idle_seconds,
                    )
                    await asyncio.to_thread(control_service, instance_name, "stop")
            except asyncio.CancelledError:
                pass

        self._idle_tasks[instance_name] = asyncio.create_task(_stop_after_idle())

    def active_count(self, instance_name: str) -> int:
        return self._active_clients.get(instance_name, 0)


failover_tracker = FailoverTracker()
on_demand_manager = OnDemandTunerManager()


def parse_udp_url(url: str) -> Tuple[str, int]:
    """Parse `udp://@239.100.0.1:1234` or `udp://0.0.0.0:1234` into (host, port)."""
    cleaned = url.strip()
    if cleaned.startswith("udp://@"):
        cleaned = "udp://" + cleaned[len("udp://@") :]
    parsed = urlparse(cleaned)
    host = parsed.hostname or "0.0.0.0"
    port = parsed.port or 1234
    return host, port


async def _stream_http_ts(
    url: str,
    connect_timeout: float = 3.5,
    read_timeout: float = 6.0,
) -> AsyncGenerator[bytes, None]:
    timeout = httpx.Timeout(connect=connect_timeout, read=read_timeout, write=5.0, pool=5.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        async with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code} desde {url}")
            async for chunk in resp.aiter_bytes(chunk_size=188 * 128):
                if chunk:
                    yield chunk


async def _stream_udp_ts(url: str, read_timeout: float = 6.0) -> AsyncGenerator[bytes, None]:
    host, port = parse_udp_url(url)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
    sock.bind(("", port))

    try:
        addr = ipaddress.ip_address(host)
        if addr.is_multicast:
            mreq = struct.pack("4s4s", socket.inet_aton(host), socket.inet_aton("0.0.0.0"))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    except ValueError:
        pass

    sock.setblocking(False)
    loop = asyncio.get_running_loop()
    try:
        while True:
            data = await asyncio.wait_for(loop.sock_recv(sock, 65536), timeout=read_timeout)
            if data:
                yield data
    finally:
        sock.close()


async def _stream_ffmpeg_pipe(url: str, read_timeout: float = 8.0) -> AsyncGenerator[bytes, None]:
    """Stream SRT, RTSP, or HLS backup URLs as MPEG-TS via zero-transcode `ffmpeg -c copy`."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError(f"ffmpeg requerido para respaldo {url}")

    cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-fflags", "+genpts+discardcorrupt"]
    if url.lower().startswith("rtsp://"):
        cmd.extend(["-rtsp_transport", "tcp"])
    cmd.extend(["-i", url, "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "mpegts", "pipe:1"])

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        assert proc.stdout is not None
        while True:
            chunk = await asyncio.wait_for(proc.stdout.read(188 * 128), timeout=read_timeout)
            if not chunk:
                break
            yield chunk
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


async def _stream_any_url(url: str) -> AsyncGenerator[bytes, None]:
    lower = url.strip().lower()
    if lower.startswith("udp://"):
        async for chunk in _stream_udp_ts(url):
            yield chunk
    elif lower.startswith(("srt://", "rtsp://")) or ".m3u8" in lower:
        async for chunk in _stream_ffmpeg_pipe(url):
            yield chunk
    elif lower.startswith(("http://", "https://")):
        async for chunk in _stream_http_ts(url):
            yield chunk
    else:
        raise ValueError(f"Protocolo de respaldo no soportado: {url}")


async def stream_with_failover(
    primary_url: str,
    backup_url: str = "",
    backup_urls: Optional[List[str]] = None,
    failover_enabled: bool = False,
    channel_id: Optional[int] = None,
    primary_healthy_hint: bool = True,
    primary_health_check: Optional[Callable[[], bool]] = None,
    return_delay_sec: int = 30,
    on_demand_instance: Optional[str] = None,
    on_demand_port: int = 4240,
    on_demand_enabled: bool = False,
    on_demand_idle_seconds: int = 60,
) -> AsyncGenerator[bytes, None]:
    """Stream MPEG-TS across N prioritized sources with hysteresis automatic return to Primary."""
    ordered_backups = resolve_backup_urls(backup_urls, backup_url) if failover_enabled else []
    has_backups = len(ordered_backups) > 0
    hysteresis = HysteresisGuard(return_delay_sec=return_delay_sec)

    if on_demand_instance:
        await on_demand_manager.acquire(on_demand_instance, on_demand_port, on_demand_enabled)

    try:
        # Loop allows seamless failback from Backup -> Primary without dropping client HTTP connection
        while True:
            should_try_primary = bool(primary_url) and (
                primary_healthy_hint
                or not has_backups
                or (primary_health_check() if primary_health_check else False)
            )
            if should_try_primary:
                if channel_id is not None:
                    failover_tracker.set_source(channel_id, "primary")
                try:
                    async for chunk in _stream_http_ts(primary_url, connect_timeout=3.0, read_timeout=5.5):
                        yield chunk
                    if not has_backups:
                        return
                    logger.warning("[FAILOVER] Primario finalizado (%s); conmutando a respaldos.", primary_url)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if not has_backups:
                        logger.debug("Primario %s falló sin respaldo: %s", primary_url, exc)
                        return
                    logger.warning("[FAILOVER] Canal #%s primario falló (%s) -> buscando respaldo.", channel_id, exc)

            if not has_backups:
                return

            # Try prioritized backups #1, #2, ... #N
            returned_to_primary = False
            hysteresis.reset()
            for idx, b_url in enumerate(ordered_backups, start=1):
                label = "backup" if len(ordered_backups) == 1 else f"backup_{idx}"
                if channel_id is not None:
                    failover_tracker.set_source(channel_id, label)

                last_check = time.monotonic()
                try:
                    async for chunk in _stream_any_url(b_url):
                        yield chunk
                        # Periodic hysteresis check for automatic return to Primary
                        if primary_url and primary_health_check:
                            now_t = time.monotonic()
                            if (now_t - last_check) >= 3.0:
                                last_check = now_t
                                if hysteresis.update(primary_health_check(), now=now_t):
                                    logger.info(
                                        "[FAILOVER] Canal #%s primario estable %ss -> retornando a Primario.",
                                        channel_id,
                                        return_delay_sec,
                                    )
                                    returned_to_primary = True
                                    primary_healthy_hint = True
                                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("[FAILOVER] Respaldo #%s (%s) falló: %s", idx, b_url, exc)
                    continue

                if returned_to_primary:
                    break

            if not returned_to_primary:
                return
    finally:
        if channel_id is not None:
            failover_tracker.set_source(channel_id, "primary")
        if on_demand_instance:
            on_demand_manager.release(on_demand_instance, on_demand_enabled, on_demand_idle_seconds)
