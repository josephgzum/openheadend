"""Live IPTV client session tracker with instant Kick, connection limits, and session webhooks."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx


@dataclass
class ActiveSession:
    session_id: str
    client_ip: str
    username: str
    channel_name: str
    stream_type: str  # dvb | restream
    target_id: int
    user_agent: str
    started_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_mono: float = field(default_factory=time.monotonic)
    bytes_sent: int = 0
    kick_event: asyncio.Event = field(default_factory=asyncio.Event)

    def to_dict(self) -> Dict[str, Any]:
        duration = max(0, int(time.monotonic() - self.started_mono))
        avg_kbps = round((self.bytes_sent * 8.0) / max(1, duration) / 1000.0, 1) if duration > 0 else 0.0
        return {
            "session_id": self.session_id,
            "client_ip": self.client_ip,
            "username": self.username,
            "channel_name": self.channel_name,
            "stream_type": self.stream_type,
            "target_id": self.target_id,
            "user_agent": self.user_agent,
            "started_at": self.started_at_iso,
            "duration_seconds": duration,
            "bytes_sent": self.bytes_sent,
            "mb_sent": round(self.bytes_sent / (1024 * 1024), 2),
            "avg_kbps": avg_kbps,
        }


async def _send_session_webhook(webhook_url: str, event_type: str, session_data: Dict[str, Any]) -> None:
    url = (webhook_url or "").strip()
    if not url:
        return
    payload = {
        "app": "OpenHeadend",
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **session_data,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            await client.post(url, json=payload)
    except Exception:
        pass


class SessionManager:
    """In-memory registry of active streaming clients across HTTP Play, Proxy, and Restream."""

    def __init__(self) -> None:
        self._sessions: Dict[str, ActiveSession] = {}

    def open_session(
        self,
        client_ip: str,
        username: str,
        channel_name: str,
        stream_type: str,
        target_id: int,
        user_agent: str = "",
        webhook_url: str = "",
    ) -> ActiveSession:
        sid = uuid.uuid4().hex[:10]
        sess = ActiveSession(
            session_id=sid,
            client_ip=client_ip or "127.0.0.1",
            username=username or "anonymous",
            channel_name=channel_name or f"Channel #{target_id}",
            stream_type=stream_type,
            target_id=target_id,
            user_agent=(user_agent or "")[:160],
        )
        self._sessions[sid] = sess
        if webhook_url:
            try:
                asyncio.create_task(_send_session_webhook(webhook_url, "session_start", sess.to_dict()))
            except RuntimeError:
                pass
        return sess

    def close_session(self, session_id: str, webhook_url: str = "") -> None:
        sess = self._sessions.pop(session_id, None)
        if sess and webhook_url:
            try:
                asyncio.create_task(_send_session_webhook(webhook_url, "session_stop", sess.to_dict()))
            except RuntimeError:
                pass

    def kick_session(self, session_id: str) -> bool:
        sess = self._sessions.get(session_id)
        if not sess:
            return False
        sess.kick_event.set()
        return True

    def count_user_sessions(self, username: str) -> int:
        if not username:
            return 0
        return sum(1 for s in self._sessions.values() if s.username == username)

    def list_sessions(self) -> List[Dict[str, Any]]:
        rows = sorted(self._sessions.values(), key=lambda s: s.started_mono)
        return [s.to_dict() for s in rows]


session_manager = SessionManager()


async def wrap_stream_with_session(
    source_gen: AsyncGenerator[bytes, None],
    client_ip: str,
    username: str,
    channel_name: str,
    stream_type: str,
    target_id: int,
    user_agent: str = "",
    webhook_url: str = "",
) -> AsyncGenerator[bytes, None]:
    """Wrap any MPEG-TS async generator to register live session stats, Kick support, and webhooks."""
    sess = session_manager.open_session(
        client_ip=client_ip,
        username=username,
        channel_name=channel_name,
        stream_type=stream_type,
        target_id=target_id,
        user_agent=user_agent,
        webhook_url=webhook_url,
    )
    try:
        async for chunk in source_gen:
            if sess.kick_event.is_set():
                break
            sess.bytes_sent += len(chunk)
            yield chunk
    finally:
        session_manager.close_session(sess.session_id, webhook_url=webhook_url)
