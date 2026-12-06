"""Real-time telemetry aggregator (system metrics + MuMuDVB 2.1.0 + systemd) with WS broadcast."""

import asyncio
import logging
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

import psutil

from app.config import settings
from app.database import SessionLocal
from app.models import Adapter, Channel, Multiplex
from app.schemas import LiveStreamOut, SignalMetrics, SystemStatsOut
from app.services.alerts import alert_manager
from app.services.dvb_hardware import get_primary_server_ip
from app.services.failover import failover_tracker, resolve_backup_urls
from app.services.metrics_history import metrics_history
from app.services.mumudvb_client import fetch_mumudvb_instance_metrics
from app.services.systemd_manager import control_service, get_service_status

logger = logging.getLogger("openheadend.watchdog")


class TunerWatchdog:
    """Astra-style per-tuner watchdog that auto-restarts stalled MuMuDVB instances.

    Triggers `systemctl restart mumudvb@<instance>` when an active HTTP-monitored
    multiplex stays unreachable or at 0 kbps for `stall_seconds`, respecting a
    per-instance cooldown to avoid restart loops.
    """

    def __init__(
        self,
        enabled: bool = True,
        stall_seconds: float = 35.0,
        cooldown_seconds: float = 90.0,
        startup_grace_seconds: float = 20.0,
    ) -> None:
        self.enabled = enabled
        self.stall_seconds = stall_seconds
        self.cooldown_seconds = cooldown_seconds
        self.startup_grace_seconds = startup_grace_seconds
        self._started_at = time.monotonic()
        self._stall_since: Dict[str, float] = {}
        self._last_restart_at: Dict[str, float] = {}
        self._restart_counts: Dict[str, int] = {}
        self._recent_events: Deque[Dict[str, Any]] = deque(maxlen=25)
        self.restarts_total: int = 0

    def evaluate(
        self,
        instance_name: str,
        service_status: str,
        unicast_enabled: bool,
        reachable: bool,
        total_bitrate_kbps: float,
        now: Optional[float] = None,
    ) -> Tuple[bool, float, str]:
        """Evaluate tuner health. Returns (should_restart, stalled_for_sec, reason)."""
        ts = now if now is not None else time.monotonic()

        # Ignore stopped/disabled tuners or tuners without HTTP monitoring
        if not self.enabled or service_status != "active" or not unicast_enabled:
            self._stall_since.pop(instance_name, None)
            return False, 0.0, ""

        # Startup grace period
        if (ts - self._started_at) < self.startup_grace_seconds:
            return False, 0.0, ""

        # Healthy traffic detected -> reset stall timer
        if reachable and total_bitrate_kbps > 0.1:
            self._stall_since.pop(instance_name, None)
            return False, 0.0, ""

        # Stalled: either MuMuDVB HTTP stopped responding or all channels report 0 kbps
        since = self._stall_since.setdefault(instance_name, ts)
        stalled_for = max(0.0, ts - since)

        if stalled_for < self.stall_seconds:
            return False, round(stalled_for, 1), ""

        last_restart = self._last_restart_at.get(instance_name, 0.0)
        if last_restart and (ts - last_restart) < self.cooldown_seconds:
            return False, round(stalled_for, 1), ""

        reason = (
            f"Sin respuesta HTTP durante {int(stalled_for)}s"
            if not reachable
            else f"Flujo congelado en 0 kbps durante {int(stalled_for)}s"
        )
        self._last_restart_at[instance_name] = ts
        self._stall_since.pop(instance_name, None)
        self._restart_counts[instance_name] = self._restart_counts.get(instance_name, 0) + 1
        self.restarts_total += 1
        return True, round(stalled_for, 1), reason

    def record_event(self, instance_name: str, reason: str, ok: bool, detail: str) -> None:
        self._recent_events.appendleft(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "instance_name": instance_name,
                "reason": reason,
                "ok": ok,
                "detail": detail,
            }
        )

    def get_instance_restarts(self, instance_name: str) -> int:
        return self._restart_counts.get(instance_name, 0)

    def summary(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "stall_seconds": self.stall_seconds,
            "cooldown_seconds": self.cooldown_seconds,
            "restarts_total": self.restarts_total,
            "recent_events": list(self._recent_events),
        }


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
        self.watchdog = TunerWatchdog(
            enabled=settings.WATCHDOG_ENABLED,
            stall_seconds=settings.WATCHDOG_STALL_SECONDS,
            cooldown_seconds=settings.WATCHDOG_COOLDOWN_SECONDS,
            startup_grace_seconds=settings.WATCHDOG_STARTUP_GRACE_SECONDS,
        )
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
                            "id": c.id,
                            "sid": c.sid,
                            "number": c.number,
                            "lcn": c.lcn,
                            "name": c.name,
                            "service_type": c.service_type,
                            "scrambled": c.scrambled,
                            "udp_ip": c.udp_ip,
                            "udp_port": c.udp_port,
                            "custom_name": c.custom_name or "",
                            "group_title": c.group_title or "",
                            "tvg_logo": c.tvg_logo or "",
                            "sort_order": c.sort_order or 0,
                            "failover_enabled": bool(c.failover_enabled),
                            "backup_url": c.backup_url or "",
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
        history_rows: List[Dict[str, Any]] = []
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
                existing_by_sid = {
                    c.sid: c
                    for c in db.query(Channel).filter(Channel.multiplex_id == m["id"]).all()
                }
                if live_channels:
                    for ch in live_channels:
                        sid = ch["sid"]
                        if sid in existing_by_sid:
                            row = existing_by_sid[sid]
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
                            row = Channel(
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
                            db.add(row)
                            db.flush()
                            existing_by_sid[sid] = row
                    db.commit()

                # Choose live channels if reachable, else fallback to stored channels
                effective_channels = live_channels if live_channels else m["stored_channels"]

                mux_bitrate_kbps = 0.0
                mux_cc_errors = 0
                mux_on_air = 0
                for ch in effective_channels:
                    sid = ch["sid"]
                    db_ch = existing_by_sid.get(sid)
                    is_live = bool(live_channels)
                    bitrate = float(ch.get("bitrate_kbps", 0.0)) if is_live else 0.0
                    is_up = bool(ch.get("is_up", False)) if is_live else False
                    cc_errors = int(ch.get("cc_errors", 0)) if is_live else 0
                    if cc_errors == 0 and signal.ts_discontinuities > 0 and is_live:
                        cc_errors = signal.ts_discontinuities

                    if svc_status == "active" and reachable and signal.has_lock and (is_up or bitrate > 0):
                        stream_status = "ON_AIR"
                        on_air_channels += 1
                        mux_on_air += 1
                    elif svc_status == "activating" or (svc_status == "active" and reachable and not signal.has_lock):
                        stream_status = "TUNING"
                    elif svc_status == "failed" or (svc_status == "active" and not reachable):
                        stream_status = "ERROR"
                    else:
                        stream_status = "OFFLINE"

                    mux_bitrate_kbps += bitrate
                    mux_cc_errors += cc_errors
                    total_stream_kbps += bitrate

                    ch_id = db_ch.id if db_ch else ch.get("id")
                    custom_name = (db_ch.custom_name or "") if db_ch else ch.get("custom_name", "")
                    group_title = (db_ch.group_title or "") if db_ch else ch.get("group_title", "")
                    tvg_logo = (db_ch.tvg_logo or "") if db_ch else ch.get("tvg_logo", "")
                    sort_order = (db_ch.sort_order or 0) if db_ch else int(ch.get("sort_order", 0))
                    failover_enabled = bool(db_ch.failover_enabled) if db_ch else bool(ch.get("failover_enabled", False))
                    backup_url = (db_ch.backup_url or "") if db_ch else ch.get("backup_url", "")
                    b_urls = resolve_backup_urls(getattr(db_ch, "backup_urls", "[]") if db_ch else "[]", backup_url)
                    return_delay = (getattr(db_ch, "failover_return_delay", 30) or 30) if db_ch else 30
                    cc_thresh = (getattr(db_ch, "failover_cc_threshold", 50) or 50) if db_ch else 50
                    active_source = failover_tracker.get_source(ch_id) if ch_id else "primary"

                    http_url = f"http://{server_ip}:{m['port_http']}/bysid/{sid}" if m["unicast"] else ""
                    play_url = f"http://{server_ip}:{settings.PORT}/api/streams/play/{ch_id}" if ch_id else ""
                    proxy_url = f"/api/streams/proxy/{m['id']}/{sid}" if (m["unicast"] or (failover_enabled and backup_url)) else ""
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
                        name=custom_name or ch["name"],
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
                        play_url=play_url,
                        proxy_url=proxy_url,
                        udp_url=udp_url,
                        channel_id=ch_id,
                        custom_name=custom_name,
                        group_title=group_title,
                        tvg_logo=tvg_logo,
                        sort_order=sort_order,
                        failover_enabled=failover_enabled,
                        backup_url=backup_url,
                        backup_urls=b_urls,
                        failover_return_delay=return_delay,
                        failover_cc_threshold=cc_thresh,
                        active_source=active_source,
                        pmt_pid=ch.get("pmt_pid"),
                        pcr_pid=ch.get("pcr_pid"),
                        pids_num=int(ch.get("pids_num", len(ch.get("pids", [])))),
                        pids=list(ch.get("pids", [])),
                    )
                    streams.append(stream_obj.model_dump())

                # Evaluate Astra-style Watchdog on active HTTP-monitored multiplexes
                should_restart, stalled_for, wd_reason = self.watchdog.evaluate(
                    instance_name=m["instance_name"],
                    service_status=svc_status,
                    unicast_enabled=bool(m["unicast"]),
                    reachable=reachable,
                    total_bitrate_kbps=mux_bitrate_kbps,
                )
                if should_restart:
                    logger.warning(
                        "[WATCHDOG] Reiniciando mumudvb@%s: %s",
                        m["instance_name"],
                        wd_reason,
                    )
                    asyncio.create_task(self._watchdog_restart_instance(m["instance_name"], wd_reason))

                # Evaluate NOC Alerts (signal loss, low C/N, CC spike, recovery)
                alert_manager.process_telemetry_multiplex(
                    instance_name=m["instance_name"],
                    mux_name=m["name"],
                    service_status=svc_status,
                    reachable=reachable,
                    has_lock=signal.has_lock,
                    cnr_db=signal.cnr_db,
                    total_bitrate_kbps=mux_bitrate_kbps,
                    cc_errors_total=mux_cc_errors,
                )

                history_rows.append(
                    {
                        "id": m["id"],
                        "instance_name": m["instance_name"],
                        "has_lock": signal.has_lock,
                        "cnr_db": signal.cnr_db,
                        "signal_dbm": signal.signal_dbm,
                        "total_bitrate_kbps": mux_bitrate_kbps,
                        "cc_errors_total": mux_cc_errors,
                        "on_air_channels": mux_on_air,
                    }
                )
                sparklines = metrics_history.get_sparklines(m["id"])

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
                        "stall_seconds": stalled_for,
                        "watchdog_restarts": self.watchdog.get_instance_restarts(m["instance_name"]),
                        "sparkline_cnr": sparklines["cnr"],
                        "sparkline_bitrate_mbps": sparklines["bitrate_mbps"],
                    }
                )
            metrics_history.record_tick(db, history_rows)
        finally:
            db.close()

        snapshot = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "system": sys_stats.model_dump(),
            "watchdog": self.watchdog.summary(),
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

    async def _watchdog_restart_instance(self, instance_name: str, reason: str) -> None:
        ok, detail = await asyncio.to_thread(control_service, instance_name, "restart")
        self.watchdog.record_event(instance_name, reason, ok, detail)
        alert_manager.notify_watchdog_restart(instance_name, reason, ok)
        if ok:
            logger.info("[WATCHDOG] Reinicio exitoso de mumudvb@%s", instance_name)
        else:
            logger.error("[WATCHDOG] Error reiniciando mumudvb@%s: %s", instance_name, detail)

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
