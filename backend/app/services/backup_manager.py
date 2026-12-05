"""Full headend JSON Backup & Restore (adapters, multiplexes, .conf, channels, settings)."""

import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.models import Adapter, AppSetting, Channel, Multiplex
from app.services.mumudvb_config import (
    generate_mumudvb_config,
    get_config_path,
    read_mumudvb_config,
    write_mumudvb_config,
)
from app.services.systemd_manager import control_service

BACKUP_SCHEMA_VERSION = "1.0"


def export_full_backup(db: Session) -> Dict[str, Any]:
    """Serialize all OpenHeadend configuration into a portable JSON structure."""
    settings_rows = db.query(AppSetting).order_by(AppSetting.key.asc()).all()
    adapters_rows = db.query(Adapter).order_by(Adapter.adapter_num.asc()).all()
    mux_rows = db.query(Multiplex).order_by(Multiplex.card.asc(), Multiplex.id.asc()).all()

    multiplexes_out: List[Dict[str, Any]] = []
    for mux in mux_rows:
        disk_conf = read_mumudvb_config(mux.instance_name) or generate_mumudvb_config(mux)
        channels_out = [
            {
                "sid": ch.sid,
                "number": ch.number,
                "lcn": ch.lcn,
                "name": ch.name,
                "provider": ch.provider,
                "service_type": ch.service_type,
                "scrambled": ch.scrambled,
                "enabled": ch.enabled,
                "udp_ip": ch.udp_ip,
                "udp_port": ch.udp_port,
                "http_path": ch.http_path,
                "video_pid": ch.video_pid,
                "audio_pids": ch.audio_pids,
                "custom_name": ch.custom_name or "",
                "group_title": ch.group_title or "",
                "tvg_logo": ch.tvg_logo or "",
                "sort_order": ch.sort_order or 0,
                "failover_enabled": bool(ch.failover_enabled),
                "backup_url": ch.backup_url or "",
            }
            for ch in sorted(mux.channels, key=lambda c: (c.sort_order or 0, c.sid))
        ]
        try:
            selected_sids = json.loads(mux.selected_sids or "[]")
        except json.JSONDecodeError:
            selected_sids = []

        multiplexes_out.append(
            {
                "name": mux.name,
                "instance_name": mux.instance_name,
                "card": mux.card,
                "tuner": mux.tuner,
                "delivery_system": mux.delivery_system,
                "freq": mux.freq,
                "bandwidth": mux.bandwidth,
                "pol": mux.pol,
                "srate": mux.srate,
                "modulation": mux.modulation,
                "coderate": mux.coderate,
                "lnb_type": mux.lnb_type,
                "lnb_lof1": mux.lnb_lof1,
                "lnb_lof2": mux.lnb_lof2,
                "lnb_slof": mux.lnb_slof,
                "diseqc_port": mux.diseqc_port,
                "autoconfiguration": mux.autoconfiguration,
                "selected_sids": selected_sids,
                "unicast": mux.unicast,
                "ip_http": mux.ip_http,
                "port_http": mux.port_http,
                "multicast_enabled": mux.multicast_enabled,
                "autoconf_ip4": mux.autoconf_ip4,
                "autoconf_multicast_port": mux.autoconf_multicast_port,
                "multicast_auto_join": mux.multicast_auto_join,
                "multicast_ttl": mux.multicast_ttl,
                "multicast_iface4": mux.multicast_iface4,
                "dvr_thread": mux.dvr_thread,
                "dvr_buffer_size": getattr(mux, "dvr_buffer_size", 4096) or 4096,
                "dvr_thread_buffer_size": mux.dvr_thread_buffer_size,
                "ring_buffer_default_size": mux.ring_buffer_default_size,
                "timeout_no_diff": getattr(mux, "timeout_no_diff", 60) or 60,
                "sap": bool(getattr(mux, "sap", False)),
                "rewrite_pat": mux.rewrite_pat,
                "rewrite_pmt": mux.rewrite_pmt,
                "rewrite_sdt": mux.rewrite_sdt,
                "filter_transport_error": mux.filter_transport_error,
                "sort_eit": mux.sort_eit,
                "extra_directives": mux.extra_directives,
                "raw_override": mux.raw_override,
                "raw_config": mux.raw_config or disk_conf,
                "disk_conf_snapshot": disk_conf,
                "enabled": mux.enabled,
                "channels": channels_out,
            }
        )

    return {
        "app": "OpenHeadend",
        "schema_version": BACKUP_SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "app_settings": {s.key: s.value for s in settings_rows},
        "adapters": [
            {
                "adapter_num": a.adapter_num,
                "alias": a.alias,
                "hardware_name": a.hardware_name,
                "active_frontend": a.active_frontend,
                "active_standard": a.active_standard,
                "service_instance": a.service_instance,
                "enabled_on_boot": a.enabled_on_boot,
            }
            for a in adapters_rows
        ],
        "multiplexes": multiplexes_out,
    }


def import_full_backup(
    db: Session,
    backup: Dict[str, Any],
    write_configs: bool = True,
    restart_services: bool = False,
) -> Dict[str, Any]:
    """Restore OpenHeadend configuration from an exported JSON backup."""
    if not isinstance(backup, dict) or backup.get("app") != "OpenHeadend":
        raise ValueError("Archivo de respaldo inválido: falta la cabecera 'app: OpenHeadend'.")

    stats = {
        "settings_restored": 0,
        "adapters_restored": 0,
        "multiplexes_restored": 0,
        "channels_restored": 0,
        "configs_written": 0,
        "services_restarted": 0,
        "warnings": [],
    }

    # 1. App settings (HTTP Play security, etc.)
    raw_settings = backup.get("app_settings", {})
    if isinstance(raw_settings, dict):
        for k, v in raw_settings.items():
            row = db.query(AppSetting).filter(AppSetting.key == str(k)).first()
            if row:
                row.value = str(v)
            else:
                db.add(AppSetting(key=str(k), value=str(v)))
            stats["settings_restored"] += 1

    # 2. Adapters (upsert by adapter_num)
    for item in backup.get("adapters", []):
        adp_num = int(item["adapter_num"])
        adp = db.query(Adapter).filter(Adapter.adapter_num == adp_num).first()
        if not adp:
            adp = Adapter(adapter_num=adp_num, present=False)
            db.add(adp)
        adp.alias = str(item.get("alias", f"Tuner {adp_num}"))
        if item.get("hardware_name") and adp.hardware_name == "Unknown DVB Adapter":
            adp.hardware_name = str(item["hardware_name"])
        adp.active_frontend = int(item.get("active_frontend", 0))
        adp.active_standard = str(item.get("active_standard", "ISDBT"))
        adp.service_instance = str(item.get("service_instance") or f"tuner{adp_num}")
        adp.enabled_on_boot = bool(item.get("enabled_on_boot", False))
        stats["adapters_restored"] += 1

    db.flush()

    # 3. Multiplexes & Channels (upsert by instance_name + sid)
    restored_instances: List[str] = []
    for item in backup.get("multiplexes", []):
        instance_name = str(item["instance_name"]).strip()
        card = int(item.get("card", 0))
        adp = db.query(Adapter).filter(Adapter.adapter_num == card).first()

        mux = db.query(Multiplex).filter(Multiplex.instance_name == instance_name).first()
        if not mux:
            mux = Multiplex(
                instance_name=instance_name,
                name=str(item.get("name", instance_name)),
                freq=int(item.get("freq", 575143)),
            )
            db.add(mux)

        mux.name = str(item.get("name", instance_name))
        mux.adapter_id = adp.id if adp else None
        mux.card = card
        mux.tuner = int(item.get("tuner", 0))
        mux.delivery_system = str(item.get("delivery_system", "ISDBT"))
        mux.freq = int(item.get("freq", 575143))
        mux.bandwidth = str(item.get("bandwidth", "6MHz"))
        mux.pol = str(item.get("pol", ""))
        mux.srate = item.get("srate")
        mux.modulation = str(item.get("modulation", ""))
        mux.coderate = str(item.get("coderate", ""))
        mux.lnb_type = str(item.get("lnb_type", "universal"))
        mux.lnb_lof1 = item.get("lnb_lof1")
        mux.lnb_lof2 = item.get("lnb_lof2")
        mux.lnb_slof = item.get("lnb_slof")
        mux.diseqc_port = item.get("diseqc_port")
        mux.autoconfiguration = str(item.get("autoconfiguration", "full"))
        mux.selected_sids = json.dumps(item.get("selected_sids", []))
        mux.unicast = bool(item.get("unicast", True))
        mux.ip_http = str(item.get("ip_http", "0.0.0.0"))
        mux.port_http = int(item.get("port_http", 4240 + card))
        mux.multicast_enabled = bool(item.get("multicast_enabled", False))
        mux.autoconf_ip4 = str(item.get("autoconf_ip4", "239.100.%card.%number"))
        mux.autoconf_multicast_port = str(item.get("autoconf_multicast_port", "10000+%number"))
        mux.multicast_auto_join = bool(item.get("multicast_auto_join", False))
        mux.multicast_ttl = int(item.get("multicast_ttl", 2))
        mux.multicast_iface4 = str(item.get("multicast_iface4", ""))
        mux.dvr_thread = bool(item.get("dvr_thread", False))
        mux.dvr_buffer_size = int(item.get("dvr_buffer_size", 4096))
        mux.dvr_thread_buffer_size = int(item.get("dvr_thread_buffer_size", 5000))
        mux.ring_buffer_default_size = int(item.get("ring_buffer_default_size", 524288))
        mux.timeout_no_diff = int(item.get("timeout_no_diff", 60))
        mux.sap = bool(item.get("sap", False))
        mux.rewrite_pat = bool(item.get("rewrite_pat", True))
        mux.rewrite_pmt = bool(item.get("rewrite_pmt", True))
        mux.rewrite_sdt = bool(item.get("rewrite_sdt", True))
        mux.filter_transport_error = bool(item.get("filter_transport_error", False))
        mux.sort_eit = bool(item.get("sort_eit", False))
        mux.extra_directives = str(item.get("extra_directives", ""))
        mux.raw_override = bool(item.get("raw_override", False))
        mux.raw_config = str(item.get("raw_config", ""))
        mux.enabled = bool(item.get("enabled", True))
        mux.config_path = str(get_config_path(instance_name))
        db.flush()
        stats["multiplexes_restored"] += 1
        restored_instances.append(instance_name)

        # Channels for this multiplex
        for ch_item in item.get("channels", []):
            sid = int(ch_item["sid"])
            ch = (
                db.query(Channel)
                .filter(Channel.multiplex_id == mux.id, Channel.sid == sid)
                .first()
            )
            if not ch:
                ch = Channel(multiplex_id=mux.id, sid=sid, name=str(ch_item.get("name", f"SID {sid}")))
                db.add(ch)
            ch.number = int(ch_item.get("number", 0))
            ch.lcn = ch_item.get("lcn")
            ch.name = str(ch_item.get("name", f"SID {sid}"))
            ch.provider = str(ch_item.get("provider", ""))
            ch.service_type = str(ch_item.get("service_type", "TV"))
            ch.scrambled = bool(ch_item.get("scrambled", False))
            ch.enabled = bool(ch_item.get("enabled", True))
            ch.udp_ip = str(ch_item.get("udp_ip", ""))
            ch.udp_port = ch_item.get("udp_port")
            ch.http_path = str(ch_item.get("http_path") or f"/bysid/{sid}")
            ch.video_pid = ch_item.get("video_pid")
            ch.audio_pids = str(ch_item.get("audio_pids", ""))
            ch.custom_name = str(ch_item.get("custom_name", ""))
            ch.group_title = str(ch_item.get("group_title", ""))
            ch.tvg_logo = str(ch_item.get("tvg_logo", ""))
            ch.sort_order = int(ch_item.get("sort_order", 0))
            ch.failover_enabled = bool(ch_item.get("failover_enabled", False))
            ch.backup_url = str(ch_item.get("backup_url", ""))
            stats["channels_restored"] += 1

        if write_configs:
            content = generate_mumudvb_config(mux)
            ok, path_str, msg = write_mumudvb_config(instance_name, content)
            mux.config_path = path_str
            if ok:
                stats["configs_written"] += 1
            else:
                stats["warnings"].append(f"{instance_name}: {msg}")

    db.commit()

    if restart_services:
        for inst in restored_instances:
            ok, msg = control_service(inst, "restart")
            if ok:
                stats["services_restarted"] += 1
            else:
                stats["warnings"].append(f"restart {inst}: {msg}")

    return stats
