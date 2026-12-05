"""24-hour RF/Bitrate history persistence, live sparklines, and Prometheus /metrics exporter."""

import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models import TunerMetricSample

PERSIST_INTERVAL_SEC = 30.0
PRUNE_INTERVAL_SEC = 600.0
HISTORY_RETENTION_HOURS = 24


def _escape_prom_label(value: Any) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


class MetricsHistoryManager:
    """Maintains fast in-memory sparklines and 24h SQLite history per multiplex."""

    def __init__(self, sparkline_points: int = 36) -> None:
        self._sparkline_points = sparkline_points
        self._cnr_ring: Dict[int, Deque[float]] = {}
        self._bitrate_ring: Dict[int, Deque[float]] = {}
        self._last_persist_at: float = 0.0
        self._last_prune_at: float = 0.0

    def record_tick(self, db: Session, mux_rows: List[Dict[str, Any]]) -> None:
        """Update live sparklines on every tick and persist to SQLite every 30 seconds."""
        now_mono = time.monotonic()

        for m in mux_rows:
            mux_id = int(m["id"])
            cnr_val = m.get("cnr_db")
            br_mbps = round(float(m.get("total_bitrate_kbps", 0.0)) / 1000.0, 2)

            cnr_buf = self._cnr_ring.setdefault(mux_id, deque(maxlen=self._sparkline_points))
            br_buf = self._bitrate_ring.setdefault(mux_id, deque(maxlen=self._sparkline_points))
            cnr_buf.append(round(float(cnr_val), 2) if cnr_val is not None else 0.0)
            br_buf.append(br_mbps)

        if (now_mono - self._last_persist_at) >= PERSIST_INTERVAL_SEC and mux_rows:
            self._last_persist_at = now_mono
            now_utc = datetime.now(timezone.utc)
            for m in mux_rows:
                db.add(
                    TunerMetricSample(
                        multiplex_id=int(m["id"]),
                        instance_name=str(m.get("instance_name", "")),
                        has_lock=bool(m.get("has_lock", False)),
                        cnr_db=m.get("cnr_db"),
                        signal_dbm=m.get("signal_dbm"),
                        bitrate_kbps=float(m.get("total_bitrate_kbps", 0.0)),
                        cc_errors=int(m.get("cc_errors_total", 0)),
                        on_air_channels=int(m.get("on_air_channels", 0)),
                        recorded_at=now_utc,
                    )
                )
            db.commit()

        if (now_mono - self._last_prune_at) >= PRUNE_INTERVAL_SEC:
            self._last_prune_at = now_mono
            cutoff = datetime.now(timezone.utc) - timedelta(hours=HISTORY_RETENTION_HOURS)
            db.query(TunerMetricSample).filter(TunerMetricSample.recorded_at < cutoff).delete(
                synchronize_session=False
            )
            db.commit()

    def get_sparklines(self, multiplex_id: int) -> Dict[str, List[float]]:
        return {
            "cnr": list(self._cnr_ring.get(multiplex_id, [])),
            "bitrate_mbps": list(self._bitrate_ring.get(multiplex_id, [])),
        }

    def query_history(
        self,
        db: Session,
        multiplex_id: int,
        hours: int = 24,
        max_points: int = 360,
    ) -> List[Dict[str, Any]]:
        clamped_hours = max(1, min(hours, 24))
        since = datetime.now(timezone.utc) - timedelta(hours=clamped_hours)
        rows = (
            db.query(TunerMetricSample)
            .filter(
                TunerMetricSample.multiplex_id == multiplex_id,
                TunerMetricSample.recorded_at >= since,
            )
            .order_by(TunerMetricSample.recorded_at.asc())
            .all()
        )
        if not rows:
            return []

        step = max(1, len(rows) // max_points) if len(rows) > max_points else 1
        sampled = rows[::step]
        if sampled[-1].id != rows[-1].id:
            sampled.append(rows[-1])

        return [
            {
                "timestamp": r.recorded_at.isoformat(),
                "has_lock": bool(r.has_lock),
                "cnr_db": round(r.cnr_db, 2) if r.cnr_db is not None else None,
                "signal_dbm": round(r.signal_dbm, 2) if r.signal_dbm is not None else None,
                "bitrate_mbps": round((r.bitrate_kbps or 0.0) / 1000.0, 2),
                "cc_errors": int(r.cc_errors or 0),
                "on_air_channels": int(r.on_air_channels or 0),
            }
            for r in sampled
        ]


def render_prometheus_metrics(snapshot: Dict[str, Any]) -> str:
    """Render latest telemetry snapshot in Prometheus exposition format 0.0.4."""
    lines: List[str] = []
    if not snapshot:
        return "# OpenHeadend telemetry initializing\n"

    sys_s = snapshot.get("system", {})
    summary = snapshot.get("summary", {})
    watchdog = snapshot.get("watchdog", {})

    lines.extend(
        [
            "# HELP openheadend_system_cpu_percent Host CPU usage percentage",
            "# TYPE openheadend_system_cpu_percent gauge",
            f"openheadend_system_cpu_percent {float(sys_s.get('cpu_percent', 0.0))}",
            "# HELP openheadend_system_ram_percent Host RAM usage percentage",
            "# TYPE openheadend_system_ram_percent gauge",
            f"openheadend_system_ram_percent {float(sys_s.get('ram_percent', 0.0))}",
            "# HELP openheadend_system_net_tx_mbps Host outgoing network traffic in Mbps",
            "# TYPE openheadend_system_net_tx_mbps gauge",
            f"openheadend_system_net_tx_mbps {float(sys_s.get('net_tx_mbps', 0.0))}",
            "# HELP openheadend_channels_on_air Total DVB channels currently on air",
            "# TYPE openheadend_channels_on_air gauge",
            f"openheadend_channels_on_air {int(summary.get('on_air_channels', 0))}",
            "# HELP openheadend_watchdog_restarts_total Total automatic tuner restarts triggered by Watchdog",
            "# TYPE openheadend_watchdog_restarts_total counter",
            f"openheadend_watchdog_restarts_total {int(watchdog.get('restarts_total', 0))}",
        ]
    )

    lines.append("# HELP openheadend_tuner_lock Tuner RF lock status (1=locked, 0=unlocked)")
    lines.append("# TYPE openheadend_tuner_lock gauge")
    lines.append("# HELP openheadend_tuner_cnr_db Tuner Carrier-to-Noise ratio in dB")
    lines.append("# TYPE openheadend_tuner_cnr_db gauge")
    lines.append("# HELP openheadend_tuner_signal_dbm Tuner signal power in dBm")
    lines.append("# TYPE openheadend_tuner_signal_dbm gauge")
    lines.append("# HELP openheadend_tuner_bitrate_kbps Aggregate multiplex bitrate in kbps")
    lines.append("# TYPE openheadend_tuner_bitrate_kbps gauge")

    for m in snapshot.get("multiplexes", []):
        sig = m.get("signal", {}) or {}
        lbl = (
            f'instance="{_escape_prom_label(m.get("instance_name"))}",'
            f'adapter="{int(m.get("card", 0))}",'
            f'standard="{_escape_prom_label(m.get("delivery_system"))}",'
            f'freq="{int(m.get("freq", 0))}"'
        )
        lines.append(f"openheadend_tuner_lock{{{lbl}}} {1 if sig.get('has_lock') else 0}")
        if sig.get("cnr_db") is not None:
            lines.append(f"openheadend_tuner_cnr_db{{{lbl}}} {float(sig['cnr_db'])}")
        if sig.get("signal_dbm") is not None:
            lines.append(f"openheadend_tuner_signal_dbm{{{lbl}}} {float(sig['signal_dbm'])}")
        lines.append(f"openheadend_tuner_bitrate_kbps{{{lbl}}} {float(m.get('total_bitrate_kbps', 0.0))}")

    lines.append("# HELP openheadend_stream_up Stream online status (1=ON_AIR, 0=offline/error)")
    lines.append("# TYPE openheadend_stream_up gauge")
    lines.append("# HELP openheadend_stream_bitrate_kbps Stream live bitrate in kbps")
    lines.append("# TYPE openheadend_stream_bitrate_kbps gauge")
    lines.append("# HELP openheadend_stream_cc_errors Stream continuity counter errors")
    lines.append("# TYPE openheadend_stream_cc_errors gauge")

    for st in snapshot.get("streams", []):
        lbl = (
            f'instance="{_escape_prom_label(st.get("instance_name"))}",'
            f'sid="{int(st.get("sid", 0))}",'
            f'name="{_escape_prom_label(st.get("name"))}"'
        )
        lines.append(f"openheadend_stream_up{{{lbl}}} {1 if st.get('status') == 'ON_AIR' else 0}")
        lines.append(f"openheadend_stream_bitrate_kbps{{{lbl}}} {float(st.get('bitrate_kbps', 0.0))}")
        lines.append(f"openheadend_stream_cc_errors{{{lbl}}} {int(st.get('cc_errors', 0))}")

    return "\n".join(lines) + "\n"


metrics_history = MetricsHistoryManager()
