"""Real-time telemetry aggregator (system metrics + MuMuDVB 2.1.0 + systemd) with WS broadcast."""

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import psutil

from app.config import settings
from app.database import SessionLocal
from app.models import Adapter, Channel, Multiplex
from app.schemas import LiveStreamOut, SignalMetrics, SystemStatsOut
from app.services.dvb_hardware import get_primary_server_ip
from app.services.mumudvb_client import fetch_mumudvb_instance_metrics
from app.services.systemd_manager import get_service_status


class TelemetryManager:
    """Polls host resources and every MuMuDVB instance, broadcasting live state via WebSocket."""

    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self._running: bool = False
        self._subscribers: Set[asyncio.Queue] = set()
        self._latest_snapshot: Dict[str, Any] = {}
        self._last_net_io = psutil.net_io_counters()
        self._last_net_ts = time.monotonic()
        self._server_ip = get_primary_server_ip()
        # Prime psutil cpu_percent
        psutil.cpu_percent(interval=None)

    def start(self) -> None:
        if not self._running:
            self._running = True
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=20)
        self._subscribers.add(q)
        if self._latest_snapshot:
            try:
                q.put_nowait(self._latest_snapshot)
            except asyncio.QueueFull:
                pass
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def get_latest_snapshot(self) -> Dict[str, Any]:
        return self._latest_snapshot

    def _collect_system_stats(self) -> SystemStatsOut:
        now = time.monotonic()
        net = psutil.net_io_counters()
        elapsed = max(0.1, now - self._last_net_ts)

        tx_bytes_sec = max(0.0, (net.bytes_sent - self._last_net_io.bytes_sent) / elapsed)
        rx_bytes_sec = max(0.0, (net.bytes_recv - self._last_net_io.bytes_recv) / elapsed)
        self._last_net_io = net
        self._last_net_ts = now

        mem = psutil.virtual_memory()
        uptime = int(time.time() - psutil.boot_time())

        return SystemStatsOut(
            cpu_percent=round(psutil.cpu_percent(interval=None), 1),
            ram_percent=round(mem.percent, 1),
            ram_used_gb=round(mem.used / (1024**3), 2),
            ram_total_gb=round(mem.total / (1024**3), 2),
            net_tx_mbps=round((tx_bytes_sec * 8.0) / 1_000_000.0, 2),
            net_rx_mbps=round((rx_bytes_sec * 8.0) / 1_000_000.0, 2),
            uptime_seconds=uptime,
            server_ip=self._server_ip,
        )

    async def collect_once(self) -> Dict[str, Any]:
        sys_stats = self._collect_system_stats()
        server_ip = sys_stats.server_ip

        db = SessionLocal()
        try:
            adapters_count = db.query(Adapter).filter(Adapter.present.is_(True)).count()
            multiplexes = db.query(Multiplex).order_by(Multiplex.card.asc(), Multiplex.id.asc()).all()
            mux_snapshots = [
                {
                    "id": m.id,
                    "name": m.name,
                    "instance_name": m.instance_name,
                    "card": m.card,
                    "tuner": m.tuner,
                    "delivery_system": m.delivery_system,
                    "freq": m.freq,
                    "unicast": m.unicast,
                    "port_http": m.port_http,
                    "multicast_enabled": m.multicast_enabled,
                    "enabled": m.enabled,
                    "stored_channels": [
                        {
                            "sid": c.sid,
                            "number": c.number,
                            "lcn": c.lcn,
                            "name": c.name,
                            "service_type": c.service_type,
                            "scrambled": c.scrambled,
                            "udp_ip": c.udp_ip,
                            "udp_port": c.udp_port,
                        }
                        for c in m.channels
                    ],
                }
                for m in multiplexes
            ]
        finally:
            db.close()

        # Poll all multiplexes concurrently
        async def _poll_mux(m: Dict[str, Any]) -> Dict[str, Any]:
            svc = await asyncio.to_thread(get_service_status, m["instance_name"])
            svc_status = str(svc.get("status", "inactive"))

            reachable = False
            signal = SignalMetrics()
            live_channels: List[Dict[str, Any]] = []

            if m["unicast"] and svc_status in ("active", "activating"):
                reachable, signal, live_channels = await fetch_mumudvb_instance_metrics(
                    port_http=m["port_http"],
                    delivery_system=m["delivery_system"],
                )

            return {
                "mux": m,
                "service_status": svc_status,
                "service_enabled": bool(svc.get("enabled", False)),
                "reachable": reachable,
                "signal": signal,
                "live_channels": live_channels,
            }

        polled = await asyncio.gather(*[_poll_mux(m) for m in mux_snapshots]) if mux_snapshots else []

        # Sync newly discovered channels into SQLite and build unified stream list
        streams: List[Dict[str, Any]] = []
        mux_summaries: List[Dict[str, Any]] = []
        active_mux_count = 0
        on_air_channels = 0
        total_stream_kbps = 0.0

        db = SessionLocal()
        try:
            for item in polled:
                m = item["mux"]
                svc_status = item["service_status"]
                reachable = item["reachable"]
                signal: SignalMetrics = item["signal"]
                live_channels: List[Dict[str, Any]] = item["live_channels"]

                if svc_status == "active":
                    active_mux_count += 1

                # Persist newly discovered live channels so offline view preserves them
                if live_channels:
                    existing = {
                        c.sid: c
                        for c in db.query(Channel).filter(Channel.multiplex_id == m["id"]).all()
                    }
                    for ch in live_channels:
                        sid = ch["sid"]
                        if sid in existing:
                            row = existing[sid]
                            row.name = ch["name"]
                            row.number = ch["number"]
                            row.lcn = ch["lcn"]
                            row.service_type = ch["service_type"]
                            row.scrambled = ch["scrambled"]
                            row.udp_ip = ch["udp_ip"]
                            row.udp_port = ch["udp_port"]
                            row.http_path = f"/bysid/{sid}"
                            row.last_bitrate_kbps = ch["bitrate_kbps"]
                        else:
                            db.add(
                                Channel(
                                    multiplex_id=m["id"],
                                    sid=sid,
                                    number=ch["number"],
                                    lcn=ch["lcn"],
                                    name=ch["name"],
                                    service_type=ch["service_type"],
                                    scrambled=ch["scrambled"],
                                    udp_ip=ch["udp_ip"],
                                    udp_port=ch["udp_port"],
                                    http_path=f"/bysid/{sid}",
                                    last_bitrate_kbps=ch["bitrate_kbps"],
                                )
                            )
                    db.commit()

                # Choose live channels if reachable, else fallback to stored channels
                effective_channels = live_channels if live_channels else m["stored_channels"]

                mux_bitrate_kbps = 0.0
                for ch in effective_channels:
                    sid = ch["sid"]
                    is_live = bool(live_channels)
                    bitrate = float(ch.get("bitrate_kbps", 0.0)) if is_live else 0.0
                    is_up = bool(ch.get("is_up", False)) if is_live else False
                    cc_errors = int(ch.get("cc_errors", 0)) if is_live else 0
                    if cc_errors == 0 and signal.ts_discontinuities > 0 and is_live:
                        cc_errors = signal.ts_discontinuities

                    if svc_status == "active" and reachable and signal.has_lock and (is_up or bitrate > 0):
                        stream_status = "ON_AIR"
                        on_air_channels += 1
                    elif svc_status == "activating" or (svc_status == "active" and reachable and not signal.has_lock):
                        stream_status = "TUNING"
                    elif svc_status == "failed" or (svc_status == "active" and not reachable):
                        stream_status = "ERROR"
                    else:
                        stream_status = "OFFLINE"

                    mux_bitrate_kbps += bitrate
                    total_stream_kbps += bitrate

                    http_url = f"http://{server_ip}:{m['port_http']}/bysid/{sid}" if m["unicast"] else ""
                    proxy_url = f"/api/streams/proxy/{m['id']}/{sid}" if m["unicast"] else ""
                    # Only expose UDP/Multicast URL when multicast output is explicitly enabled on this tuner
                    udp_ip = (ch.get("udp_ip") or "") if m["multicast_enabled"] else ""
                    udp_port = ch.get("udp_port") if m["multicast_enabled"] else None
                    udp_url = f"udp://@{udp_ip}:{udp_port}" if (m["multicast_enabled"] and udp_ip and udp_port) else ""

                    stream_obj = LiveStreamOut(
                        id=f"{m['id']}:{sid}",
                        multiplex_id=m["id"],
                        multiplex_name=m["name"],
                        instance_name=m["instance_name"],
                        adapter_num=m["card"],
                        frontend_num=m["tuner"],
                        delivery_system=m["delivery_system"],
                        freq=m["freq"],
                        sid=sid,
                        number=int(ch.get("number", 0)),
                        lcn=ch.get("lcn"),
                        name=ch["name"],
                        service_type=ch.get("service_type", "TV"),
                        scrambled=bool(ch.get("scrambled", False)),
                        status=stream_status,
                        is_up=is_up,
                        signal=signal,
                        bitrate_kbps=round(bitrate, 1),
                        cc_errors=cc_errors,
                        clients_count=int(ch.get("clients_count", 0)) if is_live else 0,
                        unicast_enabled=bool(m["unicast"]),
                        multicast_enabled=bool(m["multicast_enabled"]),
                        http_url=http_url,
                        proxy_url=proxy_url,
                        udp_url=udp_url,
                    )
                    streams.append(stream_obj.model_dump())

                mux_summaries.append(
                    {
                        "id": m["id"],
                        "name": m["name"],
                        "instance_name": m["instance_name"],
                        "card": m["card"],
                        "tuner": m["tuner"],
                        "delivery_system": m["delivery_system"],
                        "freq": m["freq"],
                        "port_http": m["port_http"],
                        "service_status": svc_status,
                        "service_enabled": item["service_enabled"],
                        "reachable": reachable,
                        "signal": signal.model_dump(),
                        "channels_count": len(effective_channels),
                        "total_bitrate_kbps": round(mux_bitrate_kbps, 1),
                    }
                )
        finally:
            db.close()

        snapshot = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "system": sys_stats.model_dump(),
            "summary": {
                "physical_adapters": adapters_count,
                "total_multiplexes": len(mux_summaries),
                "active_multiplexes": active_mux_count,
                "total_channels": len(streams),
                "on_air_channels": on_air_channels,
                "total_stream_mbps": round(total_stream_kbps / 1000.0, 2),
            },
            "multiplexes": mux_summaries,
            "streams": streams,
        }
        self._latest_snapshot = snapshot
        return snapshot

    async def _poll_loop(self) -> None:
        while self._running:
            try:
                snapshot = await self.collect_once()
                for q in list(self._subscribers):
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    try:
                        q.put_nowait(snapshot)
                    except asyncio.QueueFull:
                        pass
            except Exception:
                pass
            await asyncio.sleep(settings.TELEMETRY_INTERVAL_SEC)


telemetry_manager = TelemetryManager()
