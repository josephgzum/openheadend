"""Application configuration for OpenHeadend."""

import os
import secrets
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


def _load_or_create_jwt_secret(secret_file: Path) -> str:
    env_secret = os.getenv("OPENHEADEND_JWT_SECRET")
    if env_secret:
        return env_secret
    try:
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        if secret_file.exists():
            content = secret_file.read_text(encoding="utf-8").strip()
            if len(content) >= 32:
                return content
        generated = secrets.token_urlsafe(48)
        secret_file.write_text(generated, encoding="utf-8")
        try:
            os.chmod(secret_file, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return secrets.token_urlsafe(48)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPENHEADEND_",
        env_file=".env",
        extra="ignore",
    )

    APP_NAME: str = "OpenHeadend"
    VERSION: str = "1.0.0"
    DEBUG: bool = False

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Data and persistence
    BASE_DIR: str = "/opt/openheadend"
    DATA_DIR: str = "/var/lib/openheadend"
    DATABASE_URL: str = "sqlite:////var/lib/openheadend/openheadend.db"

    # Security & Auth
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440  # 24 hours
    DEFAULT_ADMIN_USER: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "admin"
    CORS_ORIGINS: List[str] = ["*"]

    # DVB & MuMuDVB integration paths
    MUMUDVB_BIN: str = "/usr/local/bin/mumudvb"
    MUMUDVB_CONFIG_DIR: str = "/etc/mumudvb/configs"
    MUMUDVB_SERVICE_TEMPLATE: str = "mumudvb@{instance}.service"
    DVBV5_SCAN_BIN: str = "/usr/bin/dvbv5-scan"
    DVB_FE_TOOL_BIN: str = "/usr/bin/dvb-fe-tool"
    FUSER_BIN: str = "/usr/bin/fuser"
    DVB_DEV_DIR: str = "/dev/dvb"
    USE_SUDO: bool = True

    # Polling and telemetry
    TELEMETRY_INTERVAL_SEC: float = 2.0
    MUMUDVB_HTTP_TIMEOUT_SEC: float = 2.0
    BASE_UNICAST_PORT: int = 4240

    # Astra-style automatic tuner Watchdog (auto-restart on sustained 0 kbps or frozen HTTP)
    WATCHDOG_ENABLED: bool = True
    WATCHDOG_STALL_SECONDS: float = 35.0
    WATCHDOG_COOLDOWN_SECONDS: float = 90.0
    WATCHDOG_STARTUP_GRACE_SECONDS: float = 20.0

    # Softcam / OSCam managed sidecar
    OSCAM_BIN: str = "/usr/local/bin/oscam"
    OSCAM_CONFIG_DIR: str = "/etc/openheadend/oscam"
    OSCAM_SERVICE_NAME: str = "openheadend-oscam.service"
    OSCAM_WEBIF_PORT: int = 8889

    # Frontend static bundle directory (built by Vite)
    FRONTEND_DIST_DIR: str = "/opt/openheadend/frontend/dist"

    def model_post_init(self, __context) -> None:
        if not self.JWT_SECRET:
            secret_path = Path(self.DATA_DIR) / ".jwt_secret"
            self.JWT_SECRET = _load_or_create_jwt_secret(secret_path)


settings = Settings()
