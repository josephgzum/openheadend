"""Pydantic v2 request and response schemas for OpenHeadend API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# --- Auth ---

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = Field(default="operator", pattern="^(admin|operator|viewer)$")


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime


# --- Adapters ---

class AdapterUpdateRequest(BaseModel):
    alias: Optional[str] = Field(default=None, max_length=128)
    active_frontend: Optional[int] = Field(default=None, ge=0, le=1)
    active_standard: Optional[str] = Field(default=None, max_length=32)
    pinned_adapter_num: Optional[int] = Field(default=None, ge=0, le=63)
    persist_sat_symlinks: Optional[bool] = None
    mac_address: Optional[str] = Field(default=None, max_length=32)


class AdapterServiceActionRequest(BaseModel):
    action: str = Field(..., pattern="^(start|stop|restart|enable|disable)$")


class AdapterOut(BaseModel):
    id: int
    adapter_num: int
    alias: str
    hardware_name: str
    frontend0_name: str
    frontend1_name: str
    has_frontend1: bool
    sat_symlinks_ready: bool
    active_frontend: int
    active_standard: str
    supported_standards: List[str]
    service_instance: str
    service_status: str = "inactive"
    enabled_on_boot: bool = False
    present: bool = True
    busy: bool = False
    busy_pids: List[int] = Field(default_factory=list)
    multiplex_id: Optional[int] = None
    multiplex_name: Optional[str] = None
    driver_name: str = ""
    pci_slot: str = ""
    usb_serial: str = ""
    mac_address: str = ""
    vendor_device: str = ""
    pinned_adapter_num: Optional[int] = None
    persist_sat_symlinks: bool = False


# --- Multiplexes ---

class SelectedSidItem(BaseModel):
    sid: int
    name: Optional[str] = None
    udp_ip: Optional[str] = None
    udp_port: Optional[int] = None


class MultiplexBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    instance_name: Optional[str] = Field(default=None, max_length=64)
    card: int = Field(..., ge=0, le=63)
    tuner: int = Field(default=0, ge=0, le=1)
    delivery_system: str = Field(default="ISDBT")
    freq: int = Field(..., gt=0)
    bandwidth: str = Field(default="6MHz")
    pol: str = Field(default="")
    srate: Optional[int] = Field(default=None)
    modulation: str = Field(default="")
    coderate: str = Field(default="")
    lnb_type: str = Field(default="universal")
    lnb_lof1: Optional[int] = Field(default=None)
    lnb_lof2: Optional[int] = Field(default=None)
    lnb_slof: Optional[int] = Field(default=None)
    diseqc_port: Optional[int] = Field(default=None, ge=1, le=4)

    autoconfiguration: str = Field(default="full", pattern="^(full|none)$")
    selected_sids: List[SelectedSidItem] = Field(default_factory=list)

    unicast: bool = True
    ip_http: str = Field(default="0.0.0.0")
    port_http: int = Field(default=4240, ge=1024, le=65535)

    multicast_enabled: bool = False
    autoconf_ip4: str = Field(default="239.100.%card.%number")
    autoconf_multicast_port: str = Field(default="10000+%number")
    multicast_auto_join: bool = False
    multicast_ttl: int = Field(default=2, ge=1, le=255)
    multicast_iface4: str = Field(default="")

    dvr_thread: bool = False
    dvr_buffer_size: int = Field(default=4096, ge=256, le=65536)
    dvr_thread_buffer_size: int = Field(default=5000, ge=100, le=200000)
    ring_buffer_default_size: int = Field(default=524288, ge=512, le=4194304)
    timeout_no_diff: int = Field(default=60, ge=10, le=600)
    sap: bool = False
    rewrite_pat: bool = True
    rewrite_pmt: bool = True
    rewrite_sdt: bool = True
    filter_transport_error: bool = False
    sort_eit: bool = False
    scam_support: bool = False
    softcam_id: Optional[int] = None
    decsa_delay: int = Field(default=500000, ge=0, le=5000000)
    send_delay: int = Field(default=1500000, ge=0, le=10000000)
    dont_send_scrambled: bool = False
    extra_directives: str = Field(default="")
    raw_override: bool = False
    raw_config: str = Field(default="")
    enabled: bool = True
    on_demand: bool = False
    on_demand_idle_seconds: int = Field(default=60, ge=15, le=3600)


class MultiplexCreateRequest(MultiplexBase):
    apply_and_restart: bool = False


class MultiplexUpdateRequest(MultiplexBase):
    apply_and_restart: bool = False


class MultiplexRawConfigRequest(BaseModel):
    raw_config: str
    raw_override: bool = True
    apply_and_restart: bool = False


class MultiplexOut(MultiplexBase):
    id: int
    instance_name: str
    adapter_id: Optional[int] = None
    config_path: str
    generated_config: str = ""
    service_status: str = "inactive"
    created_at: datetime
    updated_at: datetime


# --- Scanner ---

class ScanStartRequest(BaseModel):
    adapter_num: int = Field(..., ge=0, le=63)
    frontend_num: int = Field(default=0, ge=0, le=1)
    plan_id: str = Field(..., description="isdbt_peru_latam | dvbt_6mhz | dvbt_7mhz | dvbt_8mhz | dvbt2_8mhz | dvbs_manual | single_freq")
    delivery_system: Optional[str] = None
    # Single frequency or range overrides
    freq_khz: Optional[int] = None
    bandwidth_mhz: Optional[int] = Field(default=6, ge=5, le=10)
    channel_start: Optional[int] = Field(default=14, ge=1, le=69)
    channel_end: Optional[int] = Field(default=51, ge=1, le=69)
    # Satellite DVB-S/S2 fields
    sat_freq_mhz: Optional[int] = None
    polarization: Optional[str] = Field(default="H", pattern="^(H|V|L|R|h|v|l|r)$")
    symbol_rate_ksps: Optional[int] = None
    lnb_type: Optional[str] = Field(default="UNIVERSAL")  # UNIVERSAL | C-BAND | STANDARD | EXTENDED
    diseqc_port: Optional[int] = Field(default=None, ge=1, le=4)
    # Auto stop conflicting mumudvb service if busy
    stop_service_if_busy: bool = False


class ScanResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    service_name: str
    provider: str
    sid: int
    delivery_system: str
    frequency_hz: int
    bandwidth_hz: Optional[int]
    polarization: str
    symbol_rate: Optional[int]
    video_pid: Optional[int]
    audio_pids: str
    scrambled: bool
    signal_dbm: Optional[float]
    cnr_db: Optional[float]
    channel_label: str


class ScanJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    adapter_num: int
    frontend_num: int
    plan_id: str
    delivery_system: str
    status: str
    total_frequencies: int
    scanned_frequencies: int
    services_found: int
    error_message: str
    started_at: datetime
    finished_at: Optional[datetime]
    results: List[ScanResultOut] = Field(default_factory=list)


class CreateMultiplexFromScanRequest(BaseModel):
    job_id: int
    frequency_hz: int
    card: int = Field(..., ge=0, le=63)
    tuner: int = Field(default=0, ge=0, le=1)
    name: str = Field(..., min_length=1, max_length=128)
    port_http: Optional[int] = Field(default=None, ge=1024, le=65535)
    autoconfiguration: str = Field(default="full", pattern="^(full|none)$")
    sids: List[int] = Field(default_factory=list)
    multicast_enabled: bool = False
    autoconf_ip4: str = Field(default="239.100.%card.%number")
    autoconf_multicast_port: str = Field(default="10000+%number")
    apply_and_start: bool = True


# --- Live Telemetry & Streams ---

class SignalMetrics(BaseModel):
    has_lock: bool = False
    has_signal: bool = False
    has_carrier: bool = False
    has_sync: bool = False
    signal_dbm: Optional[float] = None
    signal_percent: int = 0
    cnr_db: Optional[float] = None
    cnr_percent: int = 0
    ber: int = 0
    unc: int = 0
    ts_discontinuities: int = 0


class LiveStreamOut(BaseModel):
    id: str  # "{multiplex_id}:{sid}"
    multiplex_id: int
    multiplex_name: str
    instance_name: str
    adapter_num: int
    frontend_num: int
    delivery_system: str
    freq: int
    sid: int
    number: int
    lcn: Optional[int] = None
    name: str
    service_type: str = "TV"
    scrambled: bool = False
    status: str = "OFFLINE"  # ON_AIR | TUNING | ERROR | OFFLINE
    is_up: bool = False
    signal: SignalMetrics
    bitrate_kbps: float = 0.0
    cc_errors: int = 0
    clients_count: int = 0
    unicast_enabled: bool = True
    multicast_enabled: bool = False
    http_url: str = ""
    play_url: str = ""
    proxy_url: str = ""
    udp_url: str = ""
    channel_id: Optional[int] = None
    custom_name: str = ""
    group_title: str = ""
    tvg_logo: str = ""
    sort_order: int = 0
    failover_enabled: bool = False
    backup_url: str = ""
    backup_urls: List[str] = Field(default_factory=list)
    failover_return_delay: int = 30
    failover_cc_threshold: int = 50
    active_source: str = "primary"  # primary | backup_1 | backup_2 ...
    pmt_pid: Optional[int] = None
    pcr_pid: Optional[int] = None
    pids_num: int = 0
    pids: List[Dict[str, Any]] = Field(default_factory=list)


class SystemStatsOut(BaseModel):
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    net_tx_mbps: float = 0.0
    net_rx_mbps: float = 0.0
    uptime_seconds: int = 0
    server_ip: str = "127.0.0.1"


class TelemetrySnapshot(BaseModel):
    timestamp: str
    system: SystemStatsOut
    summary: Dict[str, Any]
    multiplexes: List[Dict[str, Any]]
    streams: List[LiveStreamOut]


# --- Alerts (Telegram & Webhooks) ---

class AlertSettings(BaseModel):
    enabled: bool = False
    telegram_enabled: bool = False
    telegram_bot_token: str = Field(default="", max_length=256)
    telegram_chat_id: str = Field(default="", max_length=128)
    webhook_enabled: bool = False
    webhook_url: str = Field(default="", max_length=512)
    min_cnr_db: float = Field(default=15.0, ge=0.0, le=45.0)
    max_cc_errors: int = Field(default=10, ge=1, le=100000)
    cooldown_seconds: int = Field(default=300, ge=15, le=86400)
    alert_on_signal_loss: bool = True
    alert_on_low_cnr: bool = True
    alert_on_cc_spike: bool = True
    alert_on_watchdog_restart: bool = True
    alert_on_recovery: bool = True


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    severity: str
    event_type: str
    instance_name: str
    title: str
    message: str
    delivered_telegram: bool
    delivered_webhook: bool
    created_at: datetime


# --- Softcam / OSCam Managed Profiles ---

class SoftcamBase(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=128)
    protocol: str = Field(default="newcamd", pattern="^(newcamd|cs378x|camd35|constcw)$")
    enabled: bool = True
    host: str = Field(default="", max_length=255)
    port: int = Field(default=10000, ge=1, le=65535)
    username: str = Field(default="", max_length=128)
    password: str = Field(default="", max_length=128)
    des_key: str = Field(default="0102030405060708091011121314", max_length=64)
    caid: str = Field(default="", max_length=64)
    ident: str = Field(default="", max_length=128)
    group_num: int = Field(default=1, ge=1, le=64)
    fallback: bool = False
    reconnect_timeout: int = Field(default=20, ge=5, le=300)
    constcw_entries: str = Field(default="")
    notes: str = Field(default="", max_length=255)


class SoftcamCreateRequest(SoftcamBase):
    apply_now: bool = True


class SoftcamUpdateRequest(SoftcamBase):
    apply_now: bool = True


class SoftcamOut(SoftcamBase):
    id: int
    name: str
    connected: bool = False
    status_text: str = "OFFLINE"
    ecm_time_ms: Optional[int] = None
    ecm_ok: int = 0
    ecm_nok: int = 0
    current_caid: str = ""
    created_at: datetime
    updated_at: datetime


# --- Network / IP Restream (HTTP, UDP, HLS, RTSP, SRT) ---

class NetworkStreamBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    group_title: str = Field(default="IP Streams", max_length=128)
    tvg_logo: str = Field(default="", max_length=512)
    enabled: bool = True

    input_protocol: str = Field(default="http", pattern="^(http|udp|hls|rtsp|srt)$")
    input_url: str = Field(..., min_length=4, max_length=1024)
    backup_input_url: str = Field(default="", max_length=1024)
    rtsp_transport: str = Field(default="tcp", pattern="^(tcp|udp)$")
    srt_latency_ms: int = Field(default=200, ge=20, le=5000)
    srt_passphrase: str = Field(default="", max_length=128)

    output_http_ts: bool = True
    output_hls: bool = True
    output_udp_enabled: bool = False
    output_udp_url: str = Field(default="", max_length=512)
    output_srt_enabled: bool = False
    output_srt_url: str = Field(default="", max_length=512)

    include_in_m3u: bool = True
    on_demand: bool = False


class NetworkStreamCreateRequest(NetworkStreamBase):
    start_now: bool = True


class NetworkStreamUpdateRequest(NetworkStreamBase):
    restart_now: bool = True


class NetworkStreamOut(NetworkStreamBase):
    id: int
    slug: str
    status: str = "OFFLINE"  # ON_AIR | TUNING | ERROR | OFFLINE
    pid: int = 0
    bitrate_kbps: float = 0.0
    uptime_seconds: int = 0
    restarts: int = 0
    last_error: str = ""
    play_url: str = ""
    hls_url: str = ""
    created_at: datetime
    updated_at: datetime


# --- Channel Customization, Failover, HTTP Play Security & Backup ---

class ChannelMetadataUpdateRequest(BaseModel):
    custom_name: Optional[str] = Field(default=None, max_length=128)
    group_title: Optional[str] = Field(default=None, max_length=128)
    tvg_logo: Optional[str] = Field(default=None, max_length=512)
    sort_order: Optional[int] = Field(default=None, ge=0, le=99999)
    enabled: Optional[bool] = None
    failover_enabled: Optional[bool] = None
    backup_url: Optional[str] = Field(default=None, max_length=512)
    backup_urls: Optional[List[str]] = None
    failover_return_delay: Optional[int] = Field(default=None, ge=5, le=600)
    failover_cc_threshold: Optional[int] = Field(default=None, ge=1, le=10000)


class ChannelMetadataOut(BaseModel):
    id: int
    multiplex_id: int
    multiplex_name: str
    instance_name: str
    adapter_num: int
    sid: int
    number: int
    lcn: Optional[int] = None
    name: str
    custom_name: str = ""
    group_title: str = ""
    tvg_logo: str = ""
    sort_order: int = 0
    enabled: bool = True
    failover_enabled: bool = False
    backup_url: str = ""
    backup_urls: List[str] = Field(default_factory=list)
    failover_return_delay: int = 30
    failover_cc_threshold: int = 50
    active_source: str = "primary"
    http_url: str = ""
    play_url: str = ""


class HttpPlaySecuritySettings(BaseModel):
    token_enabled: bool = False
    token: str = Field(default="", max_length=128)
    ip_whitelist_enabled: bool = False
    ip_whitelist: List[str] = Field(default_factory=list)
    client_accounts_enabled: bool = False
    session_webhook_url: str = Field(default="", max_length=512)


class IptvClientBase(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=2, max_length=128)
    enabled: bool = True
    max_connections: int = Field(default=2, ge=1, le=500)
    allowed_ips: List[str] = Field(default_factory=list)
    expires_at: Optional[datetime] = None
    notes: str = Field(default="", max_length=255)


class IptvClientCreateRequest(IptvClientBase):
    pass


class IptvClientUpdateRequest(BaseModel):
    password: Optional[str] = Field(default=None, min_length=2, max_length=128)
    enabled: Optional[bool] = None
    max_connections: Optional[int] = Field(default=None, ge=1, le=500)
    allowed_ips: Optional[List[str]] = None
    expires_at: Optional[datetime] = None
    notes: Optional[str] = Field(default=None, max_length=255)


class IptvClientOut(IptvClientBase):
    id: int
    active_connections: int = 0
    m3u_url: str = ""
    created_at: datetime
    updated_at: datetime


class BackupImportRequest(BaseModel):
    backup: Dict[str, Any]
    write_configs: bool = True
    restart_services: bool = False
