"""Unit tests for OpenHeadend DVB/MuMuDVB/dvbv5 parsers and config generators.

Runnable with either `pytest` or standard `python3 -m unittest` without external packages.
"""

import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Lightweight shims when running outside the virtualenv (e.g., CI syntax/unit check)
if "pydantic_settings" not in sys.modules:
    fake_ps = types.ModuleType("pydantic_settings")

    class _BaseSettings:
        def __init__(self):
            for k, v in self.__class__.__dict__.items():
                if k.isupper():
                    setattr(self, k, v)

    fake_ps.BaseSettings = _BaseSettings
    fake_ps.SettingsConfigDict = dict
    sys.modules["pydantic_settings"] = fake_ps

if "httpx" not in sys.modules:
    fake_httpx = types.ModuleType("httpx")
    fake_httpx.Timeout = object
    fake_httpx.AsyncClient = object
    sys.modules["httpx"] = fake_httpx

if "pydantic" not in sys.modules:
    fake_pyd = types.ModuleType("pydantic")

    class _BaseModel:
        def __init__(self, **kwargs):
            for k, v in self.__class__.__dict__.items():
                if not k.startswith("_") and not callable(v):
                    setattr(self, k, v)
            for k, v in kwargs.items():
                setattr(self, k, v)

        def model_dump(self):
            return dict(self.__dict__)

    fake_pyd.BaseModel = _BaseModel
    fake_pyd.ConfigDict = dict
    fake_pyd.Field = lambda default=None, **_kw: default
    sys.modules["pydantic"] = fake_pyd

if "psutil" not in sys.modules:
    fake_psutil = types.ModuleType("psutil")
    fake_psutil.net_io_counters = lambda: types.SimpleNamespace(bytes_sent=0, bytes_recv=0)
    fake_psutil.cpu_percent = lambda interval=None: 0.0
    fake_psutil.virtual_memory = lambda: types.SimpleNamespace(percent=0.0, used=0, total=1)
    fake_psutil.boot_time = lambda: 0.0
    sys.modules["psutil"] = fake_psutil

if "fastapi" not in sys.modules:
    fake_fa = types.ModuleType("fastapi")
    fake_fa.HTTPException = Exception
    fake_fa.Request = object
    fake_fa.status = types.SimpleNamespace(HTTP_403_FORBIDDEN=403)
    sys.modules["fastapi"] = fake_fa

if "sqlalchemy.orm" not in sys.modules:
    fake_sa = types.ModuleType("sqlalchemy")
    fake_sa_orm = types.ModuleType("sqlalchemy.orm")
    fake_sa_orm.Session = object
    sys.modules["sqlalchemy"] = fake_sa
    sys.modules["sqlalchemy.orm"] = fake_sa_orm

if "app.auth" not in sys.modules:
    fake_auth = types.ModuleType("app.auth")
    fake_auth.decode_token = lambda _t: {}
    sys.modules["app.auth"] = fake_auth

if "app.database" not in sys.modules:
    try:
        import sqlalchemy  # noqa: F401
    except ImportError:
        pass
    fake_db = types.ModuleType("app.database")
    fake_db.SessionLocal = object
    fake_db.Base = object
    sys.modules["app.database"] = fake_db
    fake_models = types.ModuleType("app.models")
    fake_models.Adapter = object
    fake_models.AlertEvent = object
    fake_models.AppSetting = object
    fake_models.Channel = object
    fake_models.EpgProgram = object
    fake_models.IptvClientAccount = object
    fake_models.Multiplex = object
    fake_models.NetworkStream = object
    fake_models.ScanJob = object
    fake_models.ScanResult = object
    fake_models.SoftcamProfile = object
    fake_models.TunerMetricSample = object
    sys.modules["app.models"] = fake_models

from app.schemas import AlertSettings, HttpPlaySecuritySettings
from app.services.alerts import AlertManager
from app.services.dvb_hardware import parse_dvb_fe_tool_output, parse_mumudvb_list_output
from app.services.dvb_udev import generate_modprobe_conf, generate_udev_rules
from app.services.epg_extractor import (
    bcd_duration_to_seconds,
    decode_dvb_text,
    extract_eit_from_ts_bytes,
    mjd_bcd_to_datetime,
)
from app.services.failover import FailoverTracker, HysteresisGuard, parse_udp_url, resolve_backup_urls
from app.services.frequency_plans import build_dvbv5_initial_file, frequency_to_isdbt_channel
from app.services.http_play_security import check_access_rules, is_ip_allowed, validate_ip_whitelist
from app.services.metrics_history import render_prometheus_metrics
from app.services.mumudvb_client import (
    parse_channels_list_json,
    parse_playlist_m3u,
    parse_signal_power_json,
)
from app.services.mumudvb_config import generate_mumudvb_config, parse_mumudvb_config
from app.services.oscam_manager import (
    generate_constant_cw,
    generate_oscam_conf,
    generate_oscam_server,
    parse_oscam_status_xml,
)
from app.services.restream_manager import (
    build_ffmpeg_dvb_hls_cmd,
    build_ffmpeg_restream_cmd,
    enrich_srt_url,
    parse_ffmpeg_bitrate_kbps,
)
from app.services.scanner import parse_dvbv5_channel_conf, parse_dvbv5_scan_line
from app.services.sessions import SessionManager
from app.services.stream_analyzer import parse_ffprobe_output
from app.services.systemd_manager import ensure_mumudvb_runtime_directory_in_unit
from app.services.telemetry import TunerWatchdog
from app.services.tls_manager import (
    generate_self_signed_cert,
    inspect_certificate,
    load_tls_config,
    save_tls_config,
    validate_cert_key_pair,
    validate_pem_strings,
)


class TestOpenHeadendParsers(unittest.TestCase):
    def test_parse_mumudvb_list_tbs6508(self):
        sample = """
        ==================================
        MuMuDVB Version 2.1.0
        List of DVB cards:
        ==================================
        Card 0 - /dev/dvb/adapter0
          Frontend 0 : TurboSight TBS 6508 DVB-T/T2/C/ISDB-T
            Delivery systems: DVBT DVBT2 DVBC/ANNEX_A ISDBT
          Frontend 1 : TurboSight TBS 6508 DVB-S/S2/S2X
            Delivery systems: DVBS DVBS2
        Card 1 - /dev/dvb/adapter1
          Frontend 0 : TurboSight TBS 6508 DVB-T/T2/C/ISDB-T
            Delivery systems: ISDBT DVBT2
        """
        adapters = parse_mumudvb_list_output(sample)
        self.assertEqual(sorted(adapters.keys()), [0, 1])
        self.assertTrue(adapters[0].has_frontend1)
        self.assertIn("ISDBT", adapters[0].supported_standards)
        self.assertIn("DVBS2", adapters[0].supported_standards)
        self.assertIn("DVBC_ANNEX_A", adapters[0].supported_standards)
        self.assertIn("TBS 6508", adapters[0].frontend0_name)
        self.assertIn("DVB-S/S2", adapters[0].frontend1_name)

    def test_parse_dvb_fe_tool(self):
        sample = """
        Device TurboSight TBS 6508 DVB-T/T2/C/ISDB-T (/dev/dvb/adapter0/frontend0) capabilities:
             CAN_FEC_AUTO
        Supported delivery systems:
             DVBT
             DVBT2
             [ISDBT]
             DVBC/ANNEX_A
        """
        name, stds = parse_dvb_fe_tool_output(sample)
        self.assertIn("TBS 6508", name)
        self.assertEqual(stds, ["DVBT", "DVBT2", "ISDBT", "DVBC_ANNEX_A"])

    def test_parse_signal_power_variants(self):
        # 1. DVBv5 millidecibels (Si2168 / TBS6508)
        m1 = parse_signal_power_json(
            {
                "frontend_status": {"has_lock": 1, "has_signal": 1, "has_carrier": 1, "has_sync": 1},
                "strength": -48500,
                "snr": 24300,
                "ber": 0,
                "ub": 2,
                "ts_discontinuities": 1,
            },
            delivery_system="ISDBT",
        )
        self.assertTrue(m1.has_lock)
        self.assertEqual(m1.signal_dbm, -48.5)
        self.assertEqual(m1.cnr_db, 24.3)
        self.assertEqual(m1.cnr_percent, 81)
        self.assertEqual(m1.ts_discontinuities, 1)

        # 2. Nested DVBv5 scale/value format
        m2 = parse_signal_power_json(
            {
                "has_lock": True,
                "signal_strength": {"scale": "dBm", "value": -55.0},
                "snr": {"scale": "dB", "value": 14.4},
            },
            delivery_system="DVBS2",
        )
        self.assertEqual(m2.signal_dbm, -55.0)
        self.assertEqual(m2.cnr_db, 14.4)
        self.assertEqual(m2.cnr_percent, 80)

    def test_parse_channels_list_json(self):
        # Standard MuMuDVB 2.1.0 array root (traffic in kB/s -> * 8 = kbps)
        sample = [
            {
                "number": 1,
                "lcn": 2,
                "name": "LATINA HD",
                "service_id": 59201,
                "ip_multicast": "239.100.0.1",
                "port_multicast": 10001,
                "is_up": 1,
                "ratio_scrambled": 0,
                "traffic": 600.0,
                "num_clients": 3,
            }
        ]
        channels = parse_channels_list_json(sample)
        self.assertEqual(len(channels), 1)
        self.assertEqual(channels[0]["sid"], 59201)
        self.assertEqual(channels[0]["bitrate_kbps"], 4800.0)
        self.assertTrue(channels[0]["is_up"])
        self.assertFalse(channels[0]["scrambled"])
        self.assertEqual(channels[0]["udp_ip"], "239.100.0.1")
        self.assertEqual(channels[0]["udp_port"], 10001)

    def test_parse_playlist_m3u(self):
        m3u = "#EXTM3U\n#EXTINF:-1,AMERICA TV HD\nhttp://192.168.1.10:4240/bysid/59208\n"
        parsed = parse_playlist_m3u(m3u)
        self.assertEqual(parsed[0]["sid"], 59208)
        self.assertEqual(parsed[0]["name"], "AMERICA TV HD")

    def test_isdbt_peru_plan(self):
        content, ds, entries = build_dvbv5_initial_file("isdbt_peru_latam", channel_start=14, channel_end=51)
        self.assertEqual(ds, "ISDBT")
        self.assertEqual(len(entries), 38)
        self.assertEqual(entries[0]["frequency_hz"], 473143000)
        self.assertEqual(entries[-1]["frequency_hz"], 695143000)
        self.assertIn("[CH31]", content)
        self.assertIn("FREQUENCY = 575143000", content)
        self.assertEqual(frequency_to_isdbt_channel(575143000), "CH31")

    def test_generate_mumudvb_config_tbs6508_defaults_and_switches(self):
        # Default: HTTP Unicast ON, UDP/Multicast OFF, TBS6508 stable 24/7 profile
        conf_default = generate_mumudvb_config(
            {
                "name": "Nacionales CH31",
                "instance_name": "tuner0",
                "card": 0,
                "tuner": 0,
                "delivery_system": "ISDBT",
                "freq": 575143,
                "bandwidth": "6MHz",
                "unicast": True,
                "ip_http": "0.0.0.0",
                "port_http": 4240,
                "multicast_enabled": False,
            }
        )
        self.assertIn("delivery_system=ISDBT", conf_default)
        self.assertIn("freq=575143", conf_default)
        self.assertIn("bandwidth=6MHz", conf_default)
        self.assertIn("dvr_thread=0", conf_default)
        self.assertIn("dvr_buffer_size=4096", conf_default)
        self.assertIn("ring_buffer_default_size=524288", conf_default)
        self.assertIn("timeout_no_diff=60", conf_default)
        self.assertIn("rewrite_pat=1", conf_default)
        self.assertIn("rewrite_pmt=1", conf_default)
        self.assertIn("rewrite_sdt=1", conf_default)
        self.assertIn("filter_transport_error=0", conf_default)
        self.assertIn("unicast=1", conf_default)
        self.assertIn("port_http=4240", conf_default)
        self.assertIn("multicast_ipv4=0", conf_default)
        self.assertIn("multicast_ipv6=0", conf_default)
        self.assertIn("sap=0", conf_default)
        self.assertNotIn("autoconf_ip4=", conf_default)

        # Switch 2 ON (UDP/Multicast enabled), Switch 1 OFF (HTTP disabled)
        conf_udp = generate_mumudvb_config(
            {
                "name": "UDP Push CH31",
                "instance_name": "tuner1",
                "card": 1,
                "tuner": 0,
                "delivery_system": "ISDBT",
                "freq": 575143,
                "unicast": False,
                "multicast_enabled": True,
                "autoconf_ip4": "239.100.1.%number",
                "autoconf_multicast_port": "10000+%number",
                "multicast_auto_join": False,
                "multicast_ttl": 2,
            }
        )
        self.assertIn("unicast=0", conf_udp)
        self.assertNotIn("port_http=", conf_udp)
        self.assertIn("multicast_ipv4=1", conf_udp)
        self.assertIn("multicast_ipv6=0", conf_udp)
        self.assertIn("sap=0", conf_udp)
        self.assertIn("autoconf_ip4=239.100.1.%number", conf_udp)
        self.assertIn("autoconf_multicast_port=10000+%number", conf_udp)
        self.assertIn("multicast_auto_join=0", conf_udp)
        self.assertIn("multicast_ttl=2", conf_udp)

        conf_sat = generate_mumudvb_config(
            {
                "name": "Satelite C-Band",
                "instance_name": "tuner4",
                "card": 4,
                "tuner": 1,
                "delivery_system": "DVBS2",
                "freq": 3880,
                "pol": "v",
                "srate": 30000,
                "lnb_type": "cband",
                "diseqc_port": 2,
                "autoconfiguration": "full",
                "selected_sids": [{"sid": 101}, {"sid": 102}],
                "unicast": True,
                "port_http": 4244,
            }
        )
        self.assertIn("tuner=1", conf_sat)
        self.assertIn("delivery_system=DVBS2", conf_sat)
        self.assertIn("pol=v", conf_sat)
        self.assertIn("srate=30000", conf_sat)
        self.assertIn("lnb_lof_standard=5150", conf_sat)
        self.assertIn("sat_number=2", conf_sat)
        self.assertIn("autoconf_sid_list=101 102", conf_sat)

    def test_ensure_mumudvb_runtime_directory_in_unit(self):
        old_unit = "[Unit]\nDescription=MuMuDVB\n\n[Service]\nType=simple\nExecStart=/usr/local/bin/mumudvb -d -c /etc/mumudvb/configs/%i.conf\n"
        patched = ensure_mumudvb_runtime_directory_in_unit(old_unit)
        self.assertIn("RuntimeDirectory=mumudvb", patched)
        self.assertIn("RuntimeDirectoryPreserve=yes", patched)
        # Idempotent second pass
        self.assertEqual(ensure_mumudvb_runtime_directory_in_unit(patched), patched)

    def test_parse_dvbv5_scan_line(self):
        e_freq = parse_dvbv5_scan_line("Scanning frequency #18 575143000")
        self.assertEqual(e_freq["type"], "frequency")
        self.assertEqual(e_freq["index"], 18)
        self.assertEqual(e_freq["frequency_hz"], 575143000)

        e_sig = parse_dvbv5_scan_line("Lock   (0x1f) Signal= -47.20dBm C/N= 25.40dB")
        self.assertEqual(e_sig["type"], "signal")
        self.assertTrue(e_sig["locked"])
        self.assertEqual(e_sig["lock_hex"], "0x1f")
        self.assertEqual(e_sig["signal_dbm"], -47.2)
        self.assertEqual(e_sig["cnr_db"], 25.4)

        e_srv = parse_dvbv5_scan_line("Service Latina HD, provider Latina: digital television")
        self.assertEqual(e_srv["type"], "service")
        self.assertEqual(e_srv["service_name"], "Latina HD")
        self.assertEqual(e_srv["provider"], "Latina")

    def test_parse_dvbv5_channel_conf(self):
        conf = """
        [Latina HD]
            SERVICE_ID = 59201
            VIDEO_PID = 256
            AUDIO_PID = 257 258
            FREQUENCY = 575143000
            BANDWIDTH_HZ = 6000000
            DELIVERY_SYSTEM = ISDBT

        [HBO 2 HD]
            SERVICE_ID = 402
            VIDEO_PID = 1020
            AUDIO_PID = 1021
            FREQUENCY = 11880000
            POLARIZATION = HORIZONTAL
            SYMBOL_RATE = 30000000
            DELIVERY_SYSTEM = DVBS2
            SCRAMBLED = 1
        """
        services = parse_dvbv5_channel_conf(conf)
        self.assertEqual(len(services), 2)
        self.assertEqual(services[0]["service_name"], "Latina HD")
        self.assertEqual(services[0]["sid"], 59201)
        self.assertEqual(services[0]["frequency_hz"], 575143000)
        self.assertFalse(services[0]["scrambled"])
        self.assertEqual(services[1]["delivery_system"], "DVBS2")
        self.assertEqual(services[1]["polarization"], "HORIZONTAL")
        self.assertTrue(services[1]["scrambled"])

    def test_parse_existing_mumudvb_config(self):
        raw = """
        # Config existente en produccion
        card=0
        tuner=0
        delivery_system=ISDBT
        freq=575143
        bandwidth=6MHz
        autoconfiguration=full
        unicast=1
        ip_http=0.0.0.0
        port_http=4240
        multicast=1
        autoconf_ip4=239.100.0.%number
        autoconf_multicast_port=10000+%number
        multicast_auto_join=0
        """
        parsed = parse_mumudvb_config(raw, "tuner0")
        self.assertEqual(parsed["card"], 0)
        self.assertEqual(parsed["delivery_system"], "ISDBT")
        self.assertEqual(parsed["freq"], 575143)
        self.assertEqual(parsed["port_http"], 4240)
        self.assertTrue(parsed["unicast"])
        self.assertTrue(parsed["multicast_enabled"])
        self.assertTrue(parsed["raw_override"])

    def test_tuner_watchdog_stall_and_cooldown(self):
        wd = TunerWatchdog(enabled=True, stall_seconds=35.0, cooldown_seconds=90.0, startup_grace_seconds=10.0)
        wd._started_at = 100.0

        # During startup grace period -> never restart
        restart, _, _ = wd.evaluate("tuner0", "active", True, True, 0.0, now=105.0)
        self.assertFalse(restart)

        # Inactive or unicast=False -> never restart
        restart, _, _ = wd.evaluate("tuner1", "inactive", True, False, 0.0, now=200.0)
        self.assertFalse(restart)
        restart, _, _ = wd.evaluate("tuner2", "active", False, False, 0.0, now=200.0)
        self.assertFalse(restart)

        # Active tuner enters 0 kbps stall at t=200 -> still below 35s at t=220
        restart, stalled, _ = wd.evaluate("tuner0", "active", True, True, 0.0, now=200.0)
        self.assertFalse(restart)
        restart, stalled, _ = wd.evaluate("tuner0", "active", True, True, 0.0, now=220.0)
        self.assertFalse(restart)
        self.assertEqual(stalled, 20.0)

        # At t=236 (36s stalled) -> triggers automatic restart!
        restart, stalled, reason = wd.evaluate("tuner0", "active", True, True, 0.0, now=236.0)
        self.assertTrue(restart)
        self.assertIn("0 kbps", reason)
        self.assertEqual(wd.restarts_total, 1)

        # Inside 90s cooldown -> must NOT restart again even if stalled 40s
        wd.evaluate("tuner0", "active", True, True, 0.0, now=240.0)
        restart, _, _ = wd.evaluate("tuner0", "active", True, True, 0.0, now=285.0)
        self.assertFalse(restart)

        # Healthy traffic resets stall timer
        restart, stalled, _ = wd.evaluate("tuner0", "active", True, True, 4500.0, now=290.0)
        self.assertFalse(restart)
        self.assertEqual(stalled, 0.0)

    def test_http_play_security_rules(self):
        wl = validate_ip_whitelist(["127.0.0.1", "192.168.1.50", "10.10.0.0/24"])
        self.assertEqual(wl, ["127.0.0.1", "192.168.1.50", "10.10.0.0/24"])
        self.assertTrue(is_ip_allowed("192.168.1.50", wl))
        self.assertTrue(is_ip_allowed("10.10.0.77", wl))
        self.assertFalse(is_ip_allowed("192.168.2.10", wl))

        sec = HttpPlaySecuritySettings(
            token_enabled=True,
            token="supersecret123",
            ip_whitelist_enabled=True,
            ip_whitelist=wl,
        )
        ok, _ = check_access_rules(sec, "192.168.1.50", "supersecret123")
        self.assertTrue(ok)
        ok_bad_ip, _ = check_access_rules(sec, "8.8.8.8", "supersecret123")
        self.assertFalse(ok_bad_ip)
        ok_bad_key, _ = check_access_rules(sec, "192.168.1.50", "wrong")
        self.assertFalse(ok_bad_key)

    def test_failover_udp_url_and_tracker(self):
        host, port = parse_udp_url("udp://@239.100.0.1:10001")
        self.assertEqual((host, port), ("239.100.0.1", 10001))
        tracker = FailoverTracker()
        self.assertEqual(tracker.get_source(42), "primary")
        tracker.set_source(42, "backup")
        self.assertEqual(tracker.get_source(42), "backup")
        tracker.clear(42)
        self.assertEqual(tracker.get_source(42), "primary")

    def test_parse_pids_and_ffprobe_output(self):
        channels = parse_channels_list_json(
            [
                {
                    "number": 1,
                    "name": "LATINA HD",
                    "service_id": 32,
                    "pmt_pid": 256,
                    "pcr_pid": 257,
                    "is_up": 1,
                    "traffic": 500.0,
                    "pids": [
                        {"number": 257, "type": "Video (H.264)", "language": ""},
                        {"number": 258, "type": "Audio (AAC)", "language": "spa"},
                    ],
                }
            ]
        )
        self.assertEqual(channels[0]["pmt_pid"], 256)
        self.assertEqual(channels[0]["pcr_pid"], 257)
        self.assertEqual(len(channels[0]["pids"]), 2)
        self.assertEqual(channels[0]["pids"][1]["language"], "spa")

        probe = parse_ffprobe_output(
            {
                "format": {"format_long_name": "MPEG-TS (MPEG-2 Transport Stream)", "bit_rate": "5200000"},
                "streams": [
                    {
                        "id": "0x101",
                        "codec_type": "video",
                        "codec_name": "h264",
                        "profile": "High",
                        "width": 1920,
                        "height": 1080,
                        "avg_frame_rate": "30000/1001",
                        "pix_fmt": "yuv420p",
                    },
                    {
                        "id": "0x102",
                        "codec_type": "audio",
                        "codec_name": "aac_latm",
                        "channels": 2,
                        "sample_rate": "48000",
                        "tags": {"language": "spa"},
                    },
                ],
            }
        )
        self.assertTrue(probe["available"])
        self.assertEqual(probe["total_bitrate_kbps"], 5200.0)
        self.assertEqual(probe["video"][0]["resolution"], "1920x1080")
        self.assertEqual(probe["video"][0]["fps"], 29.97)
        self.assertEqual(probe["audio"][0]["codec"], "AAC_LATM")
        self.assertEqual(probe["audio"][0]["language"], "spa")

    def test_alert_manager_rules_and_cooldown(self):
        am = AlertManager()
        cfg = AlertSettings(
            enabled=True,
            min_cnr_db=15.0,
            max_cc_errors=5,
            cooldown_seconds=120,
            alert_on_signal_loss=True,
            alert_on_low_cnr=True,
            alert_on_cc_spike=True,
            alert_on_recovery=True,
        )

        # 1. Signal loss fires once, suppressed during cooldown
        a1 = am.evaluate_multiplex(cfg, "tuner0", "CH31", "active", True, False, 0.0, 0.0, 0, now=100.0)
        self.assertEqual(len(a1), 1)
        self.assertEqual(a1[0]["event_type"], "signal_loss")

        a2 = am.evaluate_multiplex(cfg, "tuner0", "CH31", "active", True, False, 0.0, 0.0, 0, now=150.0)
        self.assertEqual(a2, [])

        # 2. Signal recovers with low C/N -> emits recovery + low_cnr
        a3 = am.evaluate_multiplex(cfg, "tuner0", "CH31", "active", True, True, 12.4, 5000.0, 2, now=160.0)
        types_3 = {x["event_type"] for x in a3}
        self.assertIn("recovery", types_3)
        self.assertIn("low_cnr", types_3)

        # 3. CC error spike delta (+8 >= 5)
        a4 = am.evaluate_multiplex(cfg, "tuner0", "CH31", "active", True, True, 22.0, 5000.0, 10, now=170.0)
        self.assertEqual(len(a4), 1)
        self.assertEqual(a4[0]["event_type"], "cc_spike")

    def test_render_prometheus_metrics(self):
        snap = {
            "system": {"cpu_percent": 12.5, "ram_percent": 44.0, "net_tx_mbps": 42.8},
            "summary": {"on_air_channels": 17},
            "watchdog": {"restarts_total": 2},
            "multiplexes": [
                {
                    "instance_name": "tuner0",
                    "card": 0,
                    "delivery_system": "ISDBT",
                    "freq": 575143,
                    "total_bitrate_kbps": 14200.0,
                    "signal": {"has_lock": True, "cnr_db": 21.3, "signal_dbm": -48.0},
                }
            ],
            "streams": [
                {
                    "instance_name": "tuner0",
                    "sid": 32,
                    "name": "LATINA",
                    "status": "ON_AIR",
                    "bitrate_kbps": 4800.0,
                    "cc_errors": 0,
                }
            ],
        }
        prom = render_prometheus_metrics(snap)
        self.assertIn("openheadend_system_cpu_percent 12.5", prom)
        self.assertIn('openheadend_tuner_cnr_db{instance="tuner0",adapter="0",standard="ISDBT",freq="575143"} 21.3', prom)
        self.assertIn('openheadend_stream_up{instance="tuner0",sid="32",name="LATINA"} 1', prom)
        self.assertIn("openheadend_watchdog_restarts_total 2", prom)

    def test_softcam_config_and_dvb_eit_parser(self):
        # 1. Softcam / OSCam directives in MuMuDVB 2.1.0 .conf
        conf = generate_mumudvb_config(
            {
                "name": "Sat CA",
                "instance_name": "tuner5",
                "card": 5,
                "tuner": 1,
                "delivery_system": "DVBS2",
                "freq": 11880,
                "pol": "h",
                "srate": 30000,
                "scam_support": True,
                "decsa_delay": 600000,
                "send_delay": 1800000,
                "dont_send_scrambled": True,
            }
        )
        self.assertIn("scam_support=1", conf)
        self.assertIn("decsa_delay=600000", conf)
        self.assertIn("send_delay=1800000", conf)
        self.assertIn("dont_send_scrambled=1", conf)

        # 2. Pure-Python DVB EIT (PID 0x0012) MPEG-TS packet extraction
        dt = mjd_bcd_to_datetime(bytes([0xE6, 0x7A, 0x14, 0x30, 0x00]))
        self.assertIsNotNone(dt)
        self.assertEqual((dt.hour, dt.minute, dt.second), (14, 30, 0))
        self.assertEqual(bcd_duration_to_seconds(bytes([0x01, 0x30, 0x00])), 5400)
        self.assertEqual(decode_dvb_text(b"\x15Noticiero Central"), "Noticiero Central")

        # Build valid 188-byte MPEG-TS packet carrying PID 0x0012 EIT table 0x4E
        title = b"\x15Latina Noticias"
        text = b"\x15Edicion Mediodia"
        desc_body = b"spa" + bytes([len(title)]) + title + bytes([len(text)]) + text
        desc = bytes([0x4D, len(desc_body)]) + desc_body
        event = (
            bytes([0x00, 0x2A])  # event_id = 42
            + bytes([0xE6, 0x7A, 0x17, 0x00, 0x00])  # start UTC 17:00:00
            + bytes([0x01, 0x00, 0x00])  # duration 1h
            + bytes([(len(desc) >> 8) & 0x0F, len(desc) & 0xFF])
            + desc
        )
        # EIT header after section_length (11 bytes) + event + 4-byte dummy CRC
        body = (
            bytes([0x00, 0x20])  # service_id = 32
            + bytes([0xC1, 0x00, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x4E])
            + event
            + bytes([0, 0, 0, 0])
        )
        section = bytes([0x4E, 0xF0 | ((len(body) >> 8) & 0x0F), len(body) & 0xFF]) + body
        payload = bytes([0x00]) + section  # pointer_field = 0
        ts_pkt = bytes([0x47, 0x40, 0x12, 0x10]) + payload.ljust(184, b"\xFF")

        events = extract_eit_from_ts_bytes(ts_pkt)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["sid"], 32)
        self.assertEqual(events[0]["event_id"], 42)
        self.assertEqual(events[0]["title"], "Latina Noticias")
        self.assertEqual(events[0]["description"], "Edicion Mediodia")
        self.assertEqual(events[0]["language"], "spa")

    def test_oscam_generator_and_xml_status_parser(self):
        conf = generate_oscam_conf(webif_port=8889)
        self.assertIn("pmt_mode                      = 4", conf)
        self.assertIn("boxtype                       = pc-nodmx", conf)
        self.assertIn("httpport                      = 127.0.0.1:8889", conf)

        profiles = [
            {
                "name": "newcamd_main",
                "display_name": "Newcamd Main",
                "protocol": "newcamd",
                "enabled": True,
                "host": "10.0.0.50",
                "port": 10001,
                "username": "headend1",
                "password": "secret",
                "des_key": "0102030405060708091011121314",
                "caid": "1802",
                "group_num": 1,
                "fallback": False,
                "reconnect_timeout": 20,
            },
            {
                "name": "biss_feeds",
                "display_name": "BISS Feeds",
                "protocol": "constcw",
                "enabled": True,
                "group_num": 2,
                "fallback": True,
                "constcw_entries": "2600:000000:0001:0100:1FFF::11 22 33 66 44 55 66 FF 11 22 33 66 44 55 66 FF",
            },
        ]
        srv = generate_oscam_server(profiles, config_dir="/etc/openheadend/oscam")
        self.assertIn("label                         = newcamd_main", srv)
        self.assertIn("protocol                      = newcamd", srv)
        self.assertIn("device                        = 10.0.0.50,10001", srv)
        self.assertIn("protocol                      = constcw", srv)
        self.assertIn("device                        = /etc/openheadend/oscam/constant.cw", srv)
        self.assertIn("fallback                      = 1", srv)

        cw = generate_constant_cw(profiles)
        self.assertIn("2600:000000:0001:0100:1FFF::", cw)

        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <oscam version="1.20">
          <status>
            <client type="p" name="newcamd_main" ecmok="420" ecmnok="2">
              <request caid="1802" ecm_time="185"/>
              <connection>CONNECTED</connection>
            </client>
            <client type="r" name="biss_feeds" ecmok="50" ecmnok="0">
              <request caid="2600" ecm_time="2"/>
              <connection>CARDOK</connection>
            </client>
          </status>
        </oscam>"""
        parsed = parse_oscam_status_xml(xml)
        self.assertTrue(parsed["newcamd_main"]["connected"])
        self.assertEqual(parsed["newcamd_main"]["ecm_time_ms"], 185)
        self.assertEqual(parsed["newcamd_main"]["ecm_ok"], 420)
        self.assertEqual(parsed["newcamd_main"]["ecm_nok"], 2)
        self.assertTrue(parsed["biss_feeds"]["connected"])
        self.assertEqual(parsed["biss_feeds"]["current_caid"], "2600")

    def test_dvb_udev_and_modprobe_persistence(self):
        adapters = [
            {
                "adapter_num": 0,
                "pinned_adapter_num": 0,
                "alias": "TBS6508 Tuner 0",
                "driver_name": "tbsecp3",
                "pci_slot": "0000:03:00.0",
                "mac_address": "00:22:ab:90:12:00",
                "has_frontend1": True,
                "persist_sat_symlinks": True,
            },
            {
                "adapter_num": 1,
                "pinned_adapter_num": 1,
                "alias": "TBS6508 Tuner 1",
                "driver_name": "tbsecp3",
                "pci_slot": "0000:03:00.0",
                "mac_address": "",
                "has_frontend1": True,
                "persist_sat_symlinks": False,
            },
            {
                "adapter_num": 2,
                "pinned_adapter_num": 8,
                "alias": "USB Backup",
                "driver_name": "dvb_usb_dvbsky",
                "usb_serial": "SN-998877",
                "has_frontend1": False,
                "persist_sat_symlinks": False,
            },
        ]
        modprobe = generate_modprobe_conf(adapters)
        self.assertIn("options tbsecp3 adapter_nr=0,1", modprobe)
        self.assertIn("options dvb_usb_dvbsky adapter_nr=8", modprobe)

        udev = generate_udev_rules(adapters)
        self.assertIn('KERNELS=="0000:03:00.0"', udev)
        self.assertIn('SYMLINK+="dvb/by-mac/0022ab901200/', udev)
        self.assertIn('ATTRS{serial}=="SN-998877"', udev)
        self.assertIn('SYMLINK+="dvb/by-openheadend/adapter8/', udev)
        self.assertIn('KERNEL=="dvb0.frontend1"', udev)
        self.assertIn("ln -sf /dev/dvb/adapter0/demux0 /dev/dvb/adapter0/demux1", udev)

    def test_restream_ffmpeg_srt_hls_builders(self):
        srt = enrich_srt_url("srt://1.2.3.4:9000?mode=caller", latency_ms=300, passphrase="secretpass")
        self.assertIn("latency=300000", srt)
        self.assertIn("passphrase=secretpass", srt)

        cmd = build_ffmpeg_restream_cmd(
            {
                "input_protocol": "srt",
                "input_url": "srt://1.2.3.4:9000?mode=caller",
                "srt_latency_ms": 250,
                "output_hls": True,
                "output_udp_enabled": True,
                "output_udp_url": "udp://239.200.0.1:10001?pkt_size=1316",
                "output_srt_enabled": True,
                "output_srt_url": "srt://0.0.0.0:9001?mode=listener",
            },
            hls_dir=Path("/tmp/test_hls"),
        )
        self.assertIn("-c", cmd)
        self.assertIn("copy", cmd)
        self.assertIn("hls", cmd)
        self.assertIn("/tmp/test_hls/index.m3u8", cmd)
        self.assertIn("udp://239.200.0.1:10001?pkt_size=1316", cmd)
        self.assertIn("srt://0.0.0.0:9001?mode=listener", cmd)

        dvb_cmd = build_ffmpeg_dvb_hls_cmd("http://127.0.0.1:4240/bysid/32", Path("/tmp/dvb_hls"))
        self.assertIn("http://127.0.0.1:4240/bysid/32", dvb_cmd)
        self.assertIn("/tmp/dvb_hls/index.m3u8", dvb_cmd)

        self.assertEqual(parse_ffmpeg_bitrate_kbps("frame= 120 fps=30 bitrate=4821.3kbits/s speed=1.0x"), 4821.3)

    def test_multisource_failover_and_hysteresis(self):
        urls = resolve_backup_urls(
            '["http://127.0.0.1:4241/bysid/32", "srt://backup:9000?mode=caller"]',
            legacy_backup_url="http://127.0.0.1:4241/bysid/32",
        )
        self.assertEqual(urls, ["http://127.0.0.1:4241/bysid/32", "srt://backup:9000?mode=caller"])

        hg = HysteresisGuard(return_delay_sec=30.0)
        self.assertFalse(hg.update(True, now=100.0))
        self.assertFalse(hg.update(True, now=120.0))
        # Dip resets hysteresis timer
        self.assertFalse(hg.update(False, now=125.0))
        self.assertFalse(hg.update(True, now=130.0))
        self.assertFalse(hg.update(True, now=155.0))
        # Continuous 30s healthy -> allows failback!
        self.assertTrue(hg.update(True, now=160.0))

    def test_session_manager_kick_and_limits(self):
        sm = SessionManager()
        s1 = sm.open_session("192.168.1.20", "xui_01", "LATINA HD", "dvb", 1, "VLC/3.0")
        s2 = sm.open_session("192.168.1.21", "xui_01", "AMERICA TV", "dvb", 2, "Lavf/58")
        self.assertEqual(sm.count_user_sessions("xui_01"), 2)
        self.assertEqual(len(sm.list_sessions()), 2)

        self.assertFalse(s1.kick_event.is_set())
        self.assertTrue(sm.kick_session(s1.session_id))
        self.assertTrue(s1.kick_event.is_set())

        sm.close_session(s1.session_id)
        self.assertEqual(sm.count_user_sessions("xui_01"), 1)
        sm.close_session(s2.session_id)
        self.assertEqual(len(sm.list_sessions()), 0)

    def test_tls_manager_config_validation_and_self_signed(self):
        with tempfile.TemporaryDirectory(prefix="openheadend_tls_test_") as tmp:
            tmp_path = Path(tmp)
            cfg_file = tmp_path / "tls_config.json"

            # Default config disabled
            cfg = load_tls_config(cfg_file)
            self.assertFalse(cfg["enabled"])

            # Save and reload
            saved = save_tls_config(
                {"enabled": True, "cert_path": "/tmp/a.crt", "key_path": "/tmp/a.key"},
                cfg_file,
            )
            self.assertTrue(saved["enabled"])
            reloaded = load_tls_config(cfg_file)
            self.assertEqual(reloaded["cert_path"], "/tmp/a.crt")

            # Reject malformed PEMs
            ok_bad, _msg = validate_pem_strings("not a cert", "not a key")
            self.assertFalse(ok_bad)

            # Generate self-signed cert when openssl is installed
            if shutil.which("openssl"):
                ok, cpath, kpath, _ = generate_self_signed_cert(
                    common_name="headend.local",
                    extra_sans="10.0.0.5, tv.example.com",
                    days=365,
                    certs_dir=tmp_path / "certs",
                )
                self.assertTrue(ok)
                valid_pair, _ = validate_cert_key_pair(cpath, kpath)
                self.assertTrue(valid_pair)

                meta = inspect_certificate(cpath)
                self.assertTrue(meta["exists"])
                self.assertIn("headend.local", meta["subject"])
                self.assertIsNotNone(meta["days_remaining"])

                ok_pem, _ = validate_pem_strings(
                    Path(cpath).read_text(encoding="utf-8"),
                    Path(kpath).read_text(encoding="utf-8"),
                )
                self.assertTrue(ok_pem)


if __name__ == "__main__":
    unittest.main()
