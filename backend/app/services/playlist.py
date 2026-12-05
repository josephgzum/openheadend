"""Unified Master M3U playlist generator for XUI, Xtream UI, Flussonic, and VLC."""

from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import Multiplex
from app.services.dvb_hardware import get_primary_server_ip
from app.services.telemetry import telemetry_manager


def _sanitize_m3u_attr(value: str) -> str:
    return (value or "").replace('"', "'").replace("\n", " ").replace("\r", " ").strip()


def build_master_m3u(
    db: Session,
    host_ip: Optional[str] = None,
    mode: str = "http",
    only_online: bool = False,
) -> str:
    """Consolidate active streams from all MuMuDVB tuners into a single #EXTM3U playlist."""
    server_ip = (host_ip or get_primary_server_ip()).strip()
    snapshot = telemetry_manager.get_latest_snapshot()
    live_streams = snapshot.get("streams", []) if snapshot else []

    lines: List[str] = ["#EXTM3U"]
    emitted_keys = set()

    # 1. Prefer live telemetry streams (always reflects real-time discovered channels)
    for st in live_streams:
        if only_online and st.get("status") != "ON_AIR":
            continue
        mux_id = st["multiplex_id"]
        sid = st["sid"]
        group = _sanitize_m3u_attr(st.get("multiplex_name", f"Adapter {st.get('adapter_num', 0)}"))
        ch_name = _sanitize_m3u_attr(st.get("name", f"SID {sid}"))
        lcn = st.get("lcn") or st.get("number") or ""

        url = ""
        if mode == "udp":
            if st.get("multicast_enabled") and st.get("udp_url"):
                url = st["udp_url"]
        elif st.get("unicast_enabled", True) and st.get("http_url"):
            # Rewrite IP with the requested server_ip so LAN/WAN clients get the right address
            port_part = st["http_url"].split("://", 1)[1].split("/", 1)[0]
            port = port_part.split(":")[-1] if ":" in port_part else "4240"
            url = f"http://{server_ip}:{port}/bysid/{sid}"

        if not url:
            continue

        emitted_keys.add((mux_id, sid))
        tvg_id = f"openheadend-{mux_id}-{sid}"
        chno_attr = f' tvg-chno="{lcn}"' if lcn else ""
        lines.append(
            f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{ch_name}"{chno_attr} group-title="{group}",{ch_name}'
        )
        lines.append(url)

    # 2. Fallback to persisted channels in DB if telemetry hasn't populated yet
    if not emitted_keys and not only_online:
        multiplexes = db.query(Multiplex).filter(Multiplex.enabled.is_(True)).order_by(Multiplex.card.asc()).all()
        for mux in multiplexes:
            group = _sanitize_m3u_attr(mux.name)
            for ch in mux.channels:
                if not ch.enabled:
                    continue
                if mode == "udp":
                    url = (
                        f"udp://@{ch.udp_ip}:{ch.udp_port}"
                        if (mux.multicast_enabled and ch.udp_ip and ch.udp_port)
                        else ""
                    )
                elif mux.unicast:
                    url = f"http://{server_ip}:{mux.port_http}/bysid/{ch.sid}"
                else:
                    continue
                if not url:
                    continue
                ch_name = _sanitize_m3u_attr(ch.name)
                tvg_id = f"openheadend-{mux.id}-{ch.sid}"
                lines.append(
                    f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{ch_name}" group-title="{group}",{ch_name}'
                )
                lines.append(url)

    return "\n".join(lines) + "\n"
