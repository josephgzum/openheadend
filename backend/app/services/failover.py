"""Automatic Primary -> Backup MPEG-TS stream failover (HTTP & UDP/Multicast)."""

import asyncio
import ipaddress
import logging
import socket
import struct
from typing import AsyncGenerator, Dict, Optional, Tuple
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("openheadend.failover")


class FailoverTracker:
    """Tracks whether each channel is currently serving primary or backup."""

    def __init__(self) -> None:
        self._active_source: Dict[int, str] = {}

    def set_source(self, channel_id: int, source: str) -> None:
        self._active_source[channel_id] = source

    def get_source(self, channel_id: int) -> str:
        return self._active_source.get(channel_id, "primary")

    def clear(self, channel_id: int) -> None:
        self._active_source.pop(channel_id, None)


failover_tracker = FailoverTracker()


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


async def _stream_any_url(url: str) -> AsyncGenerator[bytes, None]:
    lower = url.strip().lower()
    if lower.startswith("udp://"):
        async for chunk in _stream_udp_ts(url):
            yield chunk
    elif lower.startswith(("http://", "https://")):
        async for chunk in _stream_http_ts(url):
            yield chunk
    else:
        raise ValueError(f"Protocolo de respaldo no soportado: {url}")


async def stream_with_failover(
    primary_url: str,
    backup_url: str = "",
    failover_enabled: bool = False,
    channel_id: Optional[int] = None,
    primary_healthy_hint: bool = True,
) -> AsyncGenerator[bytes, None]:
    """Stream MPEG-TS from primary_url and seamlessly switch to backup_url on failure/stall."""
    has_backup = bool(failover_enabled and backup_url and backup_url.strip())

    # Fast-path directly to backup when telemetry already reports primary offline/stalled
    if primary_url and (primary_healthy_hint or not has_backup):
        if channel_id is not None:
            failover_tracker.set_source(channel_id, "primary")
        try:
            async for chunk in _stream_http_ts(primary_url, connect_timeout=3.0, read_timeout=5.5):
                yield chunk
            if not has_backup:
                return
            logger.warning("[FAILOVER] Stream primario finalizó inesperadamente (%s); conmutando a respaldo.", primary_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not has_backup:
                logger.debug("Stream primario %s cerrado/falló sin respaldo: %s", primary_url, exc)
                return
            logger.warning(
                "[FAILOVER] Canal #%s primario falló (%s) -> conmutando a respaldo %s",
                channel_id,
                exc,
                backup_url,
            )

    if has_backup:
        if channel_id is not None:
            failover_tracker.set_source(channel_id, "backup")
        try:
            async for chunk in _stream_any_url(backup_url):
                yield chunk
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("[FAILOVER] Falló fuente de respaldo %s: %s", backup_url, exc)
        finally:
            if channel_id is not None:
                failover_tracker.set_source(channel_id, "primary")
