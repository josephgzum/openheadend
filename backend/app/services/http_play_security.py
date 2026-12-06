"""HTTP Play security: URL token validation and IP/CIDR allowlist enforcement."""

import base64
import ipaddress
import json
import secrets
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth import decode_token
from app.models import AppSetting, IptvClientAccount
from app.schemas import HttpPlaySecuritySettings
from app.services.sessions import session_manager

KEY_TOKEN_ENABLED = "http_play_token_enabled"
KEY_TOKEN = "http_play_token"
KEY_IP_WHITELIST_ENABLED = "http_play_ip_whitelist_enabled"
KEY_IP_WHITELIST = "http_play_ip_whitelist"
KEY_CLIENT_ACCOUNTS_ENABLED = "http_play_client_accounts_enabled"
KEY_SESSION_WEBHOOK_URL = "http_play_session_webhook_url"


def _get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    return row.value if row else default


def _set_setting(db: Session, key: str, value: str) -> None:
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))


def validate_ip_whitelist(entries: List[str]) -> List[str]:
    """Validate and normalize IPv4/IPv6 addresses and CIDR subnets."""
    cleaned: List[str] = []
    for raw in entries:
        item = raw.strip()
        if not item:
            continue
        try:
            net = ipaddress.ip_network(item, strict=False)
            normalized = str(net.network_address) if (
                (net.version == 4 and net.prefixlen == 32)
                or (net.version == 6 and net.prefixlen == 128)
            ) else str(net)
            if normalized not in cleaned:
                cleaned.append(normalized)
        except ValueError as exc:
            raise ValueError(f"IP o subred CIDR inválida: '{item}'") from exc
    return cleaned


def is_ip_allowed(client_ip: str, whitelist: List[str]) -> bool:
    """Return True if client_ip matches any IP or CIDR subnet in whitelist."""
    if not whitelist:
        return True
    try:
        addr = ipaddress.ip_address(client_ip.strip())
    except ValueError:
        return False

    for entry in whitelist:
        try:
            net = ipaddress.ip_network(entry.strip(), strict=False)
            if addr in net:
                return True
        except ValueError:
            continue
    return False


def get_http_play_security(db: Session) -> HttpPlaySecuritySettings:
    token_enabled = _get_setting(db, KEY_TOKEN_ENABLED, "false").lower() == "true"
    token = _get_setting(db, KEY_TOKEN, "")
    ip_enabled = _get_setting(db, KEY_IP_WHITELIST_ENABLED, "false").lower() == "true"
    raw_ips = _get_setting(db, KEY_IP_WHITELIST, "[]")
    try:
        ip_list = json.loads(raw_ips)
        if not isinstance(ip_list, list):
            ip_list = []
    except json.JSONDecodeError:
        ip_list = [x.strip() for x in raw_ips.replace("\n", ",").split(",") if x.strip()]

    client_accounts_enabled = _get_setting(db, KEY_CLIENT_ACCOUNTS_ENABLED, "false").lower() == "true"
    session_webhook_url = _get_setting(db, KEY_SESSION_WEBHOOK_URL, "").strip()

    return HttpPlaySecuritySettings(
        token_enabled=token_enabled,
        token=token,
        ip_whitelist_enabled=ip_enabled,
        ip_whitelist=ip_list,
        client_accounts_enabled=client_accounts_enabled,
        session_webhook_url=session_webhook_url,
    )


def save_http_play_security(db: Session, payload: HttpPlaySecuritySettings) -> HttpPlaySecuritySettings:
    token = payload.token.strip()
    if payload.token_enabled and not token:
        token = secrets.token_urlsafe(24)

    validated_ips = validate_ip_whitelist(payload.ip_whitelist)
    _set_setting(db, KEY_TOKEN_ENABLED, "true" if payload.token_enabled else "false")
    _set_setting(db, KEY_TOKEN, token)
    _set_setting(db, KEY_IP_WHITELIST_ENABLED, "true" if payload.ip_whitelist_enabled else "false")
    _set_setting(db, KEY_IP_WHITELIST, json.dumps(validated_ips))
    _set_setting(
        db,
        KEY_CLIENT_ACCOUNTS_ENABLED,
        "true" if payload.client_accounts_enabled else "false",
    )
    _set_setting(db, KEY_SESSION_WEBHOOK_URL, (payload.session_webhook_url or "").strip())
    db.commit()
    return get_http_play_security(db)


def check_access_rules(
    sec: HttpPlaySecuritySettings,
    client_ip: str,
    provided_key: Optional[str],
) -> Tuple[bool, str]:
    """Pure policy evaluator for IP whitelist and URL token."""
    if sec.ip_whitelist_enabled and sec.ip_whitelist:
        if not is_ip_allowed(client_ip, sec.ip_whitelist):
            return False, f"Acceso denegado: la IP {client_ip} no está en la lista blanca de HTTP Play."

    if sec.token_enabled and sec.token:
        if not provided_key or not secrets.compare_digest(provided_key.strip(), sec.token):
            return False, "Acceso denegado: token de HTTP Play ausente o inválido (?key=...)."

    return True, "OK"


def _has_valid_admin_jwt(request: Request, token_query: Optional[str]) -> bool:
    auth_header = request.headers.get("authorization", "")
    raw_jwt = ""
    if auth_header.lower().startswith("bearer "):
        raw_jwt = auth_header.split(" ", 1)[1].strip()
    elif token_query:
        raw_jwt = token_query.strip()
    if not raw_jwt:
        return False
    try:
        payload = decode_token(raw_jwt)
        return bool(payload.get("sub"))
    except HTTPException:
        return False


def _extract_client_credentials(request: Request) -> Tuple[Optional[str], Optional[str]]:
    u = request.query_params.get("user") or request.query_params.get("username")
    p = request.query_params.get("pass") or request.query_params.get("password")
    if u and p is not None:
        return u.strip(), p
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth_header.split(" ", 1)[1].strip()).decode("utf-8", errors="ignore")
            if ":" in decoded:
                bu, bp = decoded.split(":", 1)
                return bu.strip(), bp
        except Exception:
            pass
    return None, None


def verify_http_play_access(
    request: Request,
    db: Session,
    key_param: Optional[str] = None,
    token_param: Optional[str] = None,
    enforce_connection_limit: bool = False,
) -> HttpPlaySecuritySettings:
    """Enforce HTTP Play IP whitelist, URL token, and optional per-client IPTV accounts."""
    sec = get_http_play_security(db)
    if _has_valid_admin_jwt(request, token_param):
        request.state.iptv_user = "panel-admin"
        return sec

    client_ip = request.client.host if request.client else "127.0.0.1"
    provided = key_param or token_param or request.headers.get("x-openheadend-key")
    allowed, reason = check_access_rules(sec, client_ip, provided)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    client_user, client_pass = _extract_client_credentials(request)
    if sec.client_accounts_enabled or client_user:
        if not client_user or client_pass is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Se requieren credenciales de cliente IPTV (?user=...&pass=...).",
            )
        acct = db.query(IptvClientAccount).filter(IptvClientAccount.username == client_user).first()
        if not acct or not acct.enabled or not secrets.compare_digest(acct.password, client_pass):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cuenta IPTV inválida o deshabilitada.",
            )
        if acct.expires_at:
            exp = acct.expires_at if acct.expires_at.tzinfo else acct.expires_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cuenta IPTV expirada.")
        if acct.allowed_ips:
            client_wl = [x.strip() for x in acct.allowed_ips.replace("\n", ",").split(",") if x.strip()]
            if client_wl and not is_ip_allowed(client_ip, client_wl):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"IP {client_ip} no autorizada para la cuenta '{acct.username}'.",
                )
        if enforce_connection_limit:
            active_now = session_manager.count_user_sessions(acct.username)
            if active_now >= acct.max_connections:
                raise HTTPException(
                    status_code=429,
                    detail=f"Límite de conexiones simultáneas alcanzado ({acct.max_connections}) para '{acct.username}'.",
                )
        request.state.iptv_user = acct.username
    else:
        request.state.iptv_user = "anonymous"

    return sec
