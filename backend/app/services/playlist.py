"""Unified Master M3U playlist generator with custom metadata, logos, order & HTTP Play token."""

from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Channel, Multiplex, NetworkStream
from app.services.dvb_hardware import get_primary_server_ip
from app.services.http_play_security import get_http_play_security
from app.services.restream_manager import restream_manager
from app.services.telemetry import telemetry_manager


def _sanitize_m3u_attr(value: str) -> str:
    return (value or "").replace('"', "'").replace("\n", " ").replace("\r", " ").strip()


def build_master_m3u(
    db: Session,
    host_ip: Optional[str] = None,
    panel_port: Optional[int] = None,
    mode: str = "http",
    only_online: bool = False,
    client_user: Optional[str] = None,
    client_pass: Optional[str] = None,
) -> str:
    """Consolidate streams across all MuMuDVB tuners and IP streams into a customized #EXTM3U playlist.

    Modes:
      - `play`: Protected HTTP Play + Failover URL via OpenHeadend (`/api/streams/play/<id>`)
      - `hls` : On-demand HLS `.m3u8` URLs
      - `http`: Direct MuMuDVB HTTP Unicast (`http://<ip>:<port_http>/bysid/<sid>`)
      - `udp` : UDP / Multicast (`udp://@<ip>:<port>`)
    """
    server_ip = (host_ip or get_primary_server_ip()).strip()
    port_web = panel_port or settings.PORT
    sec = get_http_play_security(db)
    qparts: List[str] = []
    if sec.token_enabled and sec.token:
        qparts.append(f"key={sec.token}")
    if client_user and client_pass is not None:
        qparts.append(f"user={client_user}")
        qparts.append(f"pass={client_pass}")
    key_suffix = ("?" + "&".join(qparts)) if qparts else ""

    snapshot = telemetry_manager.get_latest_snapshot()
    live_streams = snapshot.get("streams", []) if snapshot else []
    live_by_key: Dict[Tuple[int, int], dict] = {
        (int(st["multiplex_id"]), int(st["sid"])): st for st in live_streams
    }

    # Load DB channels to preserve custom_name, group_title, tvg_logo, sort_order, enabled
    db_channels = (
        db.query(Channel)
        .join(Multiplex, Channel.multiplex_id == Multiplex.id)
        .filter(Multiplex.enabled.is_(True))
        .all()
    )

    entries: List[Tuple[int, int, str, str]] = []
    seen_keys = set()

    for ch in db_channels:
        if not ch.enabled:
            continue
        mux = ch.multiplex
        key = (mux.id, ch.sid)
        seen_keys.add(key)
        live = live_by_key.get(key)

        if only_online:
            is_on_air = bool(live and live.get("status") == "ON_AIR")
            has_backup = bool(ch.failover_enabled and ch.backup_url)
            if not is_on_air and not (mode == "play" and has_backup):
                continue

        display_name = _sanitize_m3u_attr(ch.custom_name or (live["name"] if live else ch.name))
        group = _sanitize_m3u_attr(ch.group_title or mux.name)
        logo = _sanitize_m3u_attr(ch.tvg_logo or "")
        lcn = ch.lcn or ch.number or ""

        url = ""
        if mode == "play":
            if mux.unicast or (ch.failover_enabled and ch.backup_url):
                url = f"http://{server_ip}:{port_web}/api/streams/play/{ch.id}{key_suffix}"
        elif mode == "hls":
            if mux.unicast:
                url = f"http://{server_ip}:{port_web}/api/hls/dvb/{ch.id}/index.m3u8{key_suffix}"
        elif mode == "udp":
            if mux.multicast_enabled:
                if live and live.get("udp_url"):
                    url = live["udp_url"]
                elif ch.udp_ip and ch.udp_port:
                    url = f"udp://@{ch.udp_ip}:{ch.udp_port}"
        else:  # http direct MuMuDVB
            if mux.unicast:
                url = f"http://{server_ip}:{mux.port_http}/bysid/{ch.sid}"

        if not url:
            continue

        tvg_id = f"openheadend-{mux.id}-{ch.sid}"
        chno_attr = f' tvg-chno="{lcn}"' if lcn else ""
        logo_attr = f' tvg-logo="{logo}"' if logo else ""
        extinf = (
            f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{display_name}"'
            f'{chno_attr}{logo_attr} group-title="{group}",{display_name}'
        )
        sort_key = ch.sort_order if (ch.sort_order and ch.sort_order > 0) else 999999
        entries.append((sort_key, mux.card * 100000 + ch.sid, extinf, url))

    # Include any newly live channels not yet committed to DB
    for key, st in live_by_key.items():
        if key in seen_keys:
            continue
        if only_online and st.get("status") != "ON_AIR":
            continue
        mux_id, sid = key
        display_name = _sanitize_m3u_attr(st.get("custom_name") or st.get("name") or f"SID {sid}")
        group = _sanitize_m3u_attr(st.get("group_title") or st.get("multiplex_name") or "OpenHeadend")
        url = ""
        if mode == "udp":
            if st.get("multicast_enabled") and st.get("udp_url"):
                url = st["udp_url"]
        elif mode == "play" and st.get("channel_id"):
            url = f"http://{server_ip}:{port_web}/api/streams/play/{st['channel_id']}{key_suffix}"
        elif st.get("unicast_enabled", True) and st.get("http_url"):
            port_part = st["http_url"].split("://", 1)[1].split("/", 1)[0]
            port = port_part.split(":")[-1] if ":" in port_part else "4240"
            url = f"http://{server_ip}:{port}/bysid/{sid}"

        if not url:
            continue

        tvg_id = f"openheadend-{mux_id}-{sid}"
        extinf = f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{display_name}" group-title="{group}",{display_name}'
        entries.append((999999, mux_id * 100000 + sid, extinf, url))

    # Include enabled pure IP / Restream channels marked include_in_m3u=True
    net_rows = (
        db.query(NetworkStream)
        .filter(NetworkStream.enabled.is_(True), NetworkStream.include_in_m3u.is_(True))
        .order_by(NetworkStream.id.asc())
        .all()
    )
    for ns in net_rows:
        st = restream_manager.get_status(ns.id)
        if only_online and st.get("status") != "ON_AIR":
            continue
        url = ""
        if mode == "udp" and ns.output_udp_enabled and ns.output_udp_url:
            url = ns.output_udp_url
        elif mode == "hls" and ns.output_hls:
            url = f"http://{server_ip}:{port_web}/api/restreams/hls/{ns.id}/index.m3u8{key_suffix}"
        elif ns.output_http_ts:
            url = f"http://{server_ip}:{port_web}/api/restreams/play/{ns.id}{key_suffix}"
        elif ns.output_hls:
            url = f"http://{server_ip}:{port_web}/api/restreams/hls/{ns.id}/index.m3u8{key_suffix}"
        if not url:
            continue
        dname = _sanitize_m3u_attr(ns.name)
        grp = _sanitize_m3u_attr(ns.group_title or "IP Streams")
        logo = _sanitize_m3u_attr(ns.tvg_logo or "")
        logo_attr = f' tvg-logo="{logo}"' if logo else ""
        extinf = f'#EXTINF:-1 tvg-id="openheadend-ip-{ns.id}" tvg-name="{dname}"{logo_attr} group-title="{grp}",{dname}'
        entries.append((999998, ns.id, extinf, url))

    entries.sort(key=lambda item: (item[0], item[1]))
    lines: List[str] = ["#EXTM3U"]
    for _s1, _s2, extinf, url in entries:
        lines.append(extinf)
        lines.append(url)
    return "\n".join(lines) + "\n"
