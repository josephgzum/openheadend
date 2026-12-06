"""Native HTTPS/TLS certificate management, PEM validation, and self-signed generator."""

import json
import os
import re
import ssl
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from app.config import settings
from app.services.dvb_hardware import get_primary_server_ip


def get_tls_config_file() -> Path:
    return Path(settings.DATA_DIR) / "tls_config.json"


def get_certs_dir() -> Path:
    return Path(settings.DATA_DIR) / "certs"


def load_tls_config(config_file: Optional[Path] = None) -> Dict[str, Any]:
    path = config_file or get_tls_config_file()
    default = {
        "enabled": False,
        "cert_path": str(get_certs_dir() / "server.crt"),
        "key_path": str(get_certs_dir() / "server.key"),
    }
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except (OSError, json.JSONDecodeError):
        pass
    return default


def save_tls_config(cfg: Dict[str, Any], config_file: Optional[Path] = None) -> Dict[str, Any]:
    path = config_file or get_tls_config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "enabled": bool(cfg.get("enabled", False)),
        "cert_path": str(cfg.get("cert_path", "")).strip(),
        "key_path": str(cfg.get("key_path", "")).strip(),
    }
    path.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    return clean


def validate_cert_key_pair(cert_path: str, key_path: str) -> Tuple[bool, str]:
    """Verify certificate and private key exist and form a valid TLS pair using stdlib ssl."""
    cp = Path(cert_path)
    kp = Path(key_path)
    if not cp.is_file():
        return False, f"Archivo de certificado no encontrado: {cert_path}"
    if not kp.is_file():
        return False, f"Archivo de llave privada no encontrado: {key_path}"
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=str(cp), keyfile=str(kp))
        return True, "Certificado y llave privada válidos."
    except (ssl.SSLError, OSError) as exc:
        return False, f"Par certificado/llave inválido: {exc}"


def validate_pem_strings(cert_pem: str, key_pem: str) -> Tuple[bool, str]:
    """Validate raw PEM certificate + private key strings before saving."""
    if "BEGIN CERTIFICATE" not in (cert_pem or ""):
        return False, "El certificado PEM debe contener '-----BEGIN CERTIFICATE-----'."
    if "PRIVATE KEY" not in (key_pem or ""):
        return False, "La llave privada PEM debe contener '-----BEGIN ... PRIVATE KEY-----'."
    with tempfile.TemporaryDirectory(prefix="openheadend_tls_") as tmp:
        cpath = Path(tmp) / "c.pem"
        kpath = Path(tmp) / "k.pem"
        cpath.write_text(cert_pem.strip() + "\n", encoding="utf-8")
        kpath.write_text(key_pem.strip() + "\n", encoding="utf-8")
        return validate_cert_key_pair(str(cpath), str(kpath))


def inspect_certificate(cert_path: str) -> Dict[str, Any]:
    """Read subject, issuer, and expiry metadata from an X.509 certificate using openssl."""
    info: Dict[str, Any] = {
        "exists": False,
        "subject": "",
        "issuer": "",
        "not_after": "",
        "days_remaining": None,
    }
    if not cert_path or not Path(cert_path).is_file():
        return info
    info["exists"] = True
    try:
        proc = subprocess.run(
            ["openssl", "x509", "-in", cert_path, "-noout", "-subject", "-issuer", "-enddate"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if line.startswith("subject="):
                    info["subject"] = line.split("=", 1)[1].strip()
                elif line.startswith("issuer="):
                    info["issuer"] = line.split("=", 1)[1].strip()
                elif line.startswith("notAfter="):
                    end_str = line.split("=", 1)[1].strip()
                    info["not_after"] = end_str
                    try:
                        exp = datetime.strptime(end_str, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                        info["days_remaining"] = max(0, (exp - datetime.now(timezone.utc)).days)
                    except ValueError:
                        pass
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return info


def generate_self_signed_cert(
    common_name: Optional[str] = None,
    extra_sans: Optional[str] = None,
    days: int = 3650,
    certs_dir: Optional[Path] = None,
) -> Tuple[bool, str, str, str]:
    """Generate a 2048-bit RSA self-signed certificate with IP/DNS SANs via openssl."""
    target_dir = certs_dir or get_certs_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    cert_path = target_dir / "selfsigned.crt"
    key_path = target_dir / "selfsigned.key"

    server_ip = get_primary_server_ip()
    cn = (common_name or server_ip or "openheadend.local").strip()

    san_items = [f"IP:{server_ip}", "IP:127.0.0.1", "DNS:localhost"]
    if re.match(r"^[a-zA-Z0-9.-]+$", cn):
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", cn):
            if f"IP:{cn}" not in san_items:
                san_items.append(f"IP:{cn}")
        else:
            san_items.append(f"DNS:{cn}")

    if extra_sans:
        for tok in re.split(r"[\s,;]+", extra_sans.strip()):
            if not tok:
                continue
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", tok):
                entry = f"IP:{tok}"
            else:
                entry = f"DNS:{tok}"
            if entry not in san_items:
                san_items.append(entry)

    cmd = [
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-sha256",
        "-days",
        str(max(30, min(days, 3650))),
        "-keyout",
        str(key_path),
        "-out",
        str(cert_path),
        "-subj",
        f"/CN={cn}/O=OpenHeadend/OU=Broadcast NOC",
        "-addext",
        f"subjectAltName={','.join(san_items)}",
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0, check=False)
        if proc.returncode != 0:
            return False, "", "", f"Error ejecutando openssl: {proc.stderr.strip()}"
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return True, str(cert_path), str(key_path), f"Certificado autofirmado generado para {cn}."
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return False, "", "", f"No se pudo invocar openssl: {exc}"


def resolve_uvicorn_ssl_kwargs() -> Dict[str, str]:
    """Return ssl_certfile/ssl_keyfile kwargs for uvicorn.run() if TLS is enabled and valid."""
    cfg = load_tls_config()
    if not cfg.get("enabled"):
        return {}
    ok, _msg = validate_cert_key_pair(cfg["cert_path"], cfg["key_path"])
    if not ok:
        return {}
    return {
        "ssl_certfile": cfg["cert_path"],
        "ssl_keyfile": cfg["key_path"],
    }
