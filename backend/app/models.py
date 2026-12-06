"""SQLAlchemy ORM models for OpenHeadend."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Adapter(Base):
    """Physical DVB adapter (/dev/dvb/adapterN)."""

    __tablename__ = "adapters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    adapter_num: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    alias: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    hardware_name: Mapped[str] = mapped_column(String(255), default="Unknown DVB Adapter")
    frontend0_name: Mapped[str] = mapped_column(String(255), default="")
    frontend1_name: Mapped[str] = mapped_column(String(255), default="")
    has_frontend1: Mapped[bool] = mapped_column(Boolean, default=False)
    sat_symlinks_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    active_frontend: Mapped[int] = mapped_column(Integer, default=0)  # 0 or 1
    active_standard: Mapped[str] = mapped_column(String(32), default="ISDBT")
    supported_standards: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    service_instance: Mapped[str] = mapped_column(String(64), default="")  # e.g. tuner0
    enabled_on_boot: Mapped[bool] = mapped_column(Boolean, default=False)
    present: Mapped[bool] = mapped_column(Boolean, default=True)
    # Persistent hardware identity & udev/modprobe pinning
    driver_name: Mapped[str] = mapped_column(String(64), default="")
    pci_slot: Mapped[str] = mapped_column(String(64), default="")
    usb_serial: Mapped[str] = mapped_column(String(128), default="")
    mac_address: Mapped[str] = mapped_column(String(32), default="")
    vendor_device: Mapped[str] = mapped_column(String(32), default="")
    pinned_adapter_num: Mapped[int | None] = mapped_column(Integer, nullable=True)
    persist_sat_symlinks: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    multiplexes: Mapped[list["Multiplex"]] = relationship(
        "Multiplex", back_populates="adapter", cascade="all, delete-orphan"
    )


class Multiplex(Base):
    """A MuMuDVB 2.1.0 tuner configuration bound to a physical adapter and frequency."""

    __tablename__ = "multiplexes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    instance_name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)  # e.g. tuner0
    adapter_id: Mapped[int | None] = mapped_column(ForeignKey("adapters.id", ondelete="SET NULL"), nullable=True)
    card: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tuner: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # frontend 0 or 1

    # Tuning parameters
    delivery_system: Mapped[str] = mapped_column(String(32), nullable=False, default="ISDBT")
    freq: Mapped[int] = mapped_column(Integer, nullable=False)  # kHz for terrestrial/cable, MHz for satellite
    bandwidth: Mapped[str] = mapped_column(String(16), default="6MHz")  # 6MHz, 7MHz, 8MHz, auto
    pol: Mapped[str] = mapped_column(String(8), default="")  # h, v, l, r (satellite)
    srate: Mapped[int | None] = mapped_column(Integer, nullable=True)  # kS/s (satellite/cable)
    modulation: Mapped[str] = mapped_column(String(32), default="")  # QAM64, PSK8, etc.
    coderate: Mapped[str] = mapped_column(String(16), default="")  # auto, 3/4, etc.
    lnb_type: Mapped[str] = mapped_column(String(32), default="universal")  # universal, standard, cband
    lnb_lof1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lnb_lof2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lnb_slof: Mapped[int | None] = mapped_column(Integer, nullable=True)
    diseqc_port: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1..4 (sat_number)

    # Channel selection mode
    autoconfiguration: Mapped[str] = mapped_column(String(16), default="full")  # full | none
    selected_sids: Mapped[str] = mapped_column(Text, default="[]")  # JSON array of ints or objects

    # HTTP Unicast output
    unicast: Mapped[bool] = mapped_column(Boolean, default=True)
    ip_http: Mapped[str] = mapped_column(String(64), default="0.0.0.0")
    port_http: Mapped[int] = mapped_column(Integer, default=4240)

    # UDP Push / Multicast output (for XUI / Flussonic / IPTV headends)
    multicast_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    autoconf_ip4: Mapped[str] = mapped_column(String(64), default="239.100.%card.%number")
    autoconf_multicast_port: Mapped[str] = mapped_column(String(64), default="10000+%number")
    multicast_auto_join: Mapped[bool] = mapped_column(Boolean, default=False)
    multicast_ttl: Mapped[int] = mapped_column(Integer, default=2)
    multicast_iface4: Mapped[str] = mapped_column(String(64), default="")

    # Performance & DVB table rewriting (TBS6508 24/7 stability defaults)
    dvr_thread: Mapped[bool] = mapped_column(Boolean, default=False)
    dvr_buffer_size: Mapped[int] = mapped_column(Integer, default=4096)
    dvr_thread_buffer_size: Mapped[int] = mapped_column(Integer, default=5000)
    ring_buffer_default_size: Mapped[int] = mapped_column(Integer, default=524288)
    timeout_no_diff: Mapped[int] = mapped_column(Integer, default=60)
    sap: Mapped[bool] = mapped_column(Boolean, default=False)
    rewrite_pat: Mapped[bool] = mapped_column(Boolean, default=True)
    rewrite_pmt: Mapped[bool] = mapped_column(Boolean, default=True)
    rewrite_sdt: Mapped[bool] = mapped_column(Boolean, default=True)
    filter_transport_error: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_eit: Mapped[bool] = mapped_column(Boolean, default=False)
    # Softcam / OSCam software descrambling (MuMuDVB 2.1.0 scam_support)
    scam_support: Mapped[bool] = mapped_column(Boolean, default=False)
    softcam_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decsa_delay: Mapped[int] = mapped_column(Integer, default=500000)
    send_delay: Mapped[int] = mapped_column(Integer, default=1500000)
    dont_send_scrambled: Mapped[bool] = mapped_column(Boolean, default=False)
    extra_directives: Mapped[str] = mapped_column(Text, default="")
    raw_override: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_config: Mapped[str] = mapped_column(Text, default="")

    config_path: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    on_demand: Mapped[bool] = mapped_column(Boolean, default=False)
    on_demand_idle_seconds: Mapped[int] = mapped_column(Integer, default=60)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    adapter: Mapped["Adapter | None"] = relationship("Adapter", back_populates="multiplexes")
    channels: Mapped[list["Channel"]] = relationship(
        "Channel", back_populates="multiplex", cascade="all, delete-orphan"
    )


class Channel(Base):
    """Persisted DVB service/channel belonging to a Multiplex."""

    __tablename__ = "channels"
    __table_args__ = (UniqueConstraint("multiplex_id", "sid", name="uq_multiplex_sid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    multiplex_id: Mapped[int] = mapped_column(ForeignKey("multiplexes.id", ondelete="CASCADE"), nullable=False)
    sid: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, default=0)
    lcn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(128), default="")
    service_type: Mapped[str] = mapped_column(String(64), default="TV")
    scrambled: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    udp_ip: Mapped[str] = mapped_column(String(64), default="")
    udp_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    http_path: Mapped[str] = mapped_column(String(128), default="")
    video_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_pids: Mapped[str] = mapped_column(String(128), default="")
    last_bitrate_kbps: Mapped[float] = mapped_column(Float, default=0.0)
    # Custom M3U metadata & stream failover
    custom_name: Mapped[str] = mapped_column(String(128), default="")
    group_title: Mapped[str] = mapped_column(String(128), default="")
    tvg_logo: Mapped[str] = mapped_column(String(512), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    failover_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    backup_url: Mapped[str] = mapped_column(String(512), default="")
    backup_urls: Mapped[str] = mapped_column(Text, default="[]")  # JSON ordered list of N backup URLs
    failover_return_delay: Mapped[int] = mapped_column(Integer, default=30)
    failover_cc_threshold: Mapped[int] = mapped_column(Integer, default=50)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    multiplex: Mapped["Multiplex"] = relationship("Multiplex", back_populates="channels")


class ScanJob(Base):
    """Frequency scan history executed via dvbv5-scan."""

    __tablename__ = "scan_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    adapter_num: Mapped[int] = mapped_column(Integer, nullable=False)
    frontend_num: Mapped[int] = mapped_column(Integer, default=0)
    plan_id: Mapped[str] = mapped_column(String(64), nullable=False)
    delivery_system: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending, running, completed, failed, cancelled
    total_frequencies: Mapped[int] = mapped_column(Integer, default=0)
    scanned_frequencies: Mapped[int] = mapped_column(Integer, default=0)
    services_found: Mapped[int] = mapped_column(Integer, default=0)
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    error_message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["ScanResult"]] = relationship(
        "ScanResult", back_populates="job", cascade="all, delete-orphan"
    )


class ScanResult(Base):
    """Individual DVB service discovered during a ScanJob."""

    __tablename__ = "scan_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("scan_jobs.id", ondelete="CASCADE"), nullable=False)
    service_name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(128), default="")
    sid: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_system: Mapped[str] = mapped_column(String(32), nullable=False)
    frequency_hz: Mapped[int] = mapped_column(Integer, nullable=False)
    bandwidth_hz: Mapped[int | None] = mapped_column(Integer, nullable=True)
    polarization: Mapped[str] = mapped_column(String(16), default="")
    symbol_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_pids: Mapped[str] = mapped_column(String(128), default="")
    scrambled: Mapped[bool] = mapped_column(Boolean, default=False)
    signal_dbm: Mapped[float | None] = mapped_column(Float, nullable=True)
    cnr_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    channel_label: Mapped[str] = mapped_column(String(32), default="")  # e.g. CH31

    job: Mapped["ScanJob"] = relationship("ScanJob", back_populates="results")


class AppSetting(Base):
    """Persistent key-value configuration (HTTP Play security token, IP whitelist, alerts, etc.)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class AlertEvent(Base):
    """Persisted history of NOC alert notifications (signal loss, low C/N, CC spike, watchdog)."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    severity: Mapped[str] = mapped_column(String(16), default="warning")  # info | warning | critical | recovery
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    instance_name: Mapped[str] = mapped_column(String(64), default="", index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="")
    delivered_telegram: Mapped[bool] = mapped_column(Boolean, default=False)
    delivered_webhook: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class TunerMetricSample(Base):
    """24-hour rolling telemetry history sampled every 30s per multiplex."""

    __tablename__ = "tuner_metric_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    multiplex_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    instance_name: Mapped[str] = mapped_column(String(64), default="")
    has_lock: Mapped[bool] = mapped_column(Boolean, default=False)
    cnr_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    signal_dbm: Mapped[float | None] = mapped_column(Float, nullable=True)
    bitrate_kbps: Mapped[float] = mapped_column(Float, default=0.0)
    cc_errors: Mapped[int] = mapped_column(Integer, default=0)
    on_air_channels: Mapped[int] = mapped_column(Integer, default=0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class EpgProgram(Base):
    """DVB EIT Electronic Program Guide event exported to XMLTV (/api/epg/guide.xml)."""

    __tablename__ = "epg_programs"
    __table_args__ = (UniqueConstraint("multiplex_id", "sid", "event_id", name="uq_epg_mux_sid_evt"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    multiplex_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    sid: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    event_id: Mapped[int] = mapped_column(Integer, nullable=False)
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    stop_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(8), default="spa")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class SoftcamProfile(Base):
    """Managed Softcam / OSCam reader profile (Newcamd, CS378X, Camd35, ConstCW/BISS)."""

    __tablename__ = "softcams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    protocol: Mapped[str] = mapped_column(String(24), default="newcamd", nullable=False)  # newcamd | cs378x | camd35 | constcw
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    host: Mapped[str] = mapped_column(String(255), default="")
    port: Mapped[int] = mapped_column(Integer, default=10000)
    username: Mapped[str] = mapped_column(String(128), default="")
    password: Mapped[str] = mapped_column(String(128), default="")
    des_key: Mapped[str] = mapped_column(String(64), default="0102030405060708091011121314")
    caid: Mapped[str] = mapped_column(String(64), default="")
    ident: Mapped[str] = mapped_column(String(128), default="")
    group_num: Mapped[int] = mapped_column(Integer, default=1)
    fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    reconnect_timeout: Mapped[int] = mapped_column(Integer, default=20)
    constcw_entries: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class NetworkStream(Base):
    """Pure IP input / Restream channel (HTTP, UDP/RTP, HLS, RTSP, SRT) with HTTP-TS/HLS/UDP/SRT outputs."""

    __tablename__ = "network_streams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    slug: Mapped[str] = mapped_column(String(96), unique=True, index=True, nullable=False)
    group_title: Mapped[str] = mapped_column(String(128), default="IP Streams")
    tvg_logo: Mapped[str] = mapped_column(String(512), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Input source
    input_protocol: Mapped[str] = mapped_column(String(16), default="http", nullable=False)  # http|udp|hls|rtsp|srt
    input_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    backup_input_url: Mapped[str] = mapped_column(String(1024), default="")
    rtsp_transport: Mapped[str] = mapped_column(String(8), default="tcp")  # tcp | udp
    srt_latency_ms: Mapped[int] = mapped_column(Integer, default=200)
    srt_passphrase: Mapped[str] = mapped_column(String(128), default="")

    # Output protocols (zero-transcode -c copy)
    output_http_ts: Mapped[bool] = mapped_column(Boolean, default=True)
    output_hls: Mapped[bool] = mapped_column(Boolean, default=True)
    output_udp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    output_udp_url: Mapped[str] = mapped_column(String(512), default="")
    output_srt_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    output_srt_url: Mapped[str] = mapped_column(String(512), default="")

    include_in_m3u: Mapped[bool] = mapped_column(Boolean, default=True)
    on_demand: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class IptvClientAccount(Base):
    """Per-client IPTV account with username/password, concurrent connection limit, and IP rules."""

    __tablename__ = "iptv_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    password: Mapped[str] = mapped_column(String(128), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_connections: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    allowed_ips: Mapped[str] = mapped_column(Text, default="")  # comma/newline separated IPs or CIDRs
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
