"""Real-time NOC Alerting engine (Telegram Bot + Webhooks) with cooldown and recovery."""

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AlertEvent, AppSetting
from app.schemas import AlertSettings

logger = logging.getLogger("openheadend.alerts")
ALERTS_SETTING_KEY = "alerts_config"


def get_alert_settings(db: Session) -> AlertSettings:
    row = db.query(AppSetting).filter(AppSetting.key == ALERTS_SETTING_KEY).first()
    if not row or not row.value:
        return AlertSettings()
    try:
        return AlertSettings(**json.loads(row.value))
    except Exception:
        return AlertSettings()


def save_alert_settings(db: Session, payload: AlertSettings) -> AlertSettings:
    serialized = json.dumps(payload.model_dump())
    row = db.query(AppSetting).filter(AppSetting.key == ALERTS_SETTING_KEY).first()
    if row:
        row.value = serialized
    else:
        db.add(AppSetting(key=ALERTS_SETTING_KEY, value=serialized))
    db.commit()
    alert_manager.invalidate_cache()
    return payload


def _severity_emoji(severity: str) -> str:
    return {
        "critical": "🔴",
        "warning": "🟡",
        "recovery": "🟢",
        "info": "🔵",
    }.get(severity, "⚪")


async def _send_telegram(bot_token: str, chat_id: str, title: str, message: str, severity: str) -> Tuple[bool, str]:
    token = bot_token.strip()
    chat = chat_id.strip()
    if not token or not chat:
        return False, "Falta Bot Token o Chat ID de Telegram."
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    text = f"{_severity_emoji(severity)} *OpenHeadend — {title}*\n{message}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0)) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": chat,
                    "text": text,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": True,
                },
            )
            if resp.status_code == 200:
                return True, "Enviado a Telegram."
            return False, f"Telegram HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        return False, f"Error conectando a Telegram: {exc}"


async def _send_webhook(
    webhook_url: str,
    severity: str,
    event_type: str,
    instance_name: str,
    title: str,
    message: str,
) -> Tuple[bool, str]:
    url = webhook_url.strip()
    if not url:
        return False, "Falta URL de Webhook."
    summary_line = f"{_severity_emoji(severity)} **OpenHeadend — {title}**\n{message}"
    payload = {
        # Compatible with Discord ("content"), Slack ("text"), and generic NOC receivers
        "content": summary_line,
        "text": summary_line,
        "app": "OpenHeadend",
        "severity": severity,
        "event_type": event_type,
        "instance_name": instance_name,
        "title": title,
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0)) as client:
            resp = await client.post(url, json=payload)
            if 200 <= resp.status_code < 300:
                return True, f"Webhook HTTP {resp.status_code}."
            return False, f"Webhook HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        return False, f"Error conectando a Webhook: {exc}"


class AlertManager:
    """Evaluates telemetry conditions, enforces anti-spam cooldowns, and dispatches alerts."""

    def __init__(self) -> None:
        self._cached_cfg: Optional[AlertSettings] = None
        self._cache_ts: float = 0.0
        self._last_sent: Dict[Tuple[str, str], float] = {}
        self._down_instances: set[str] = set()
        self._last_cc_by_instance: Dict[str, int] = {}

    def invalidate_cache(self) -> None:
        self._cached_cfg = None
        self._cache_ts = 0.0

    def _load_config(self) -> AlertSettings:
        now = time.monotonic()
        if self._cached_cfg is not None and (now - self._cache_ts) < 10.0:
            return self._cached_cfg
        db = SessionLocal()
        try:
            self._cached_cfg = get_alert_settings(db)
            self._cache_ts = now
            return self._cached_cfg
        finally:
            db.close()

    def should_fire(self, instance_name: str, event_type: str, cooldown_sec: int, now: Optional[float] = None) -> bool:
        ts = now if now is not None else time.monotonic()
        key = (instance_name, event_type)
        prev = self._last_sent.get(key, 0.0)
        if prev and (ts - prev) < cooldown_sec:
            return False
        self._last_sent[key] = ts
        return True

    def evaluate_multiplex(
        self,
        cfg: AlertSettings,
        instance_name: str,
        mux_name: str,
        service_status: str,
        reachable: bool,
        has_lock: bool,
        cnr_db: Optional[float],
        total_bitrate_kbps: float,
        cc_errors_total: int,
        now: Optional[float] = None,
    ) -> List[Dict[str, str]]:
        """Pure evaluation of alert conditions for one multiplex. Returns list of alert dicts."""
        alerts: List[Dict[str, str]] = []
        if not cfg.enabled or service_status != "active":
            return alerts

        ts = now if now is not None else time.monotonic()
        is_down = (not reachable) or (not has_lock)

        if is_down:
            self._down_instances.add(instance_name)
            if cfg.alert_on_signal_loss and self.should_fire(instance_name, "signal_loss", cfg.cooldown_seconds, ts):
                detail = "MuMuDVB sin respuesta HTTP" if not reachable else "Pérdida de enganche RF (NO LOCK)"
                alerts.append(
                    {
                        "severity": "critical",
                        "event_type": "signal_loss",
                        "instance_name": instance_name,
                        "title": f"Caída de señal en {instance_name}",
                        "message": f"Múltiplex: {mux_name}\nDetalle: {detail}",
                    }
                )
            return alerts

        # Recovery transition
        if instance_name in self._down_instances and has_lock and total_bitrate_kbps > 0.1:
            self._down_instances.discard(instance_name)
            if cfg.alert_on_recovery:
                alerts.append(
                    {
                        "severity": "recovery",
                        "event_type": "recovery",
                        "instance_name": instance_name,
                        "title": f"Señal recuperada en {instance_name}",
                        "message": (
                            f"Múltiplex: {mux_name}\n"
                            f"C/N: {cnr_db if cnr_db is not None else '--'} dB • "
                            f"Bitrate: {round(total_bitrate_kbps / 1000.0, 2)} Mbps"
                        ),
                    }
                )

        # Low C/N threshold
        if (
            cfg.alert_on_low_cnr
            and cnr_db is not None
            and cnr_db < cfg.min_cnr_db
            and self.should_fire(instance_name, "low_cnr", cfg.cooldown_seconds, ts)
        ):
            alerts.append(
                {
                    "severity": "warning",
                    "event_type": "low_cnr",
                    "instance_name": instance_name,
                    "title": f"C/N bajo en {instance_name} ({cnr_db:.1f} dB)",
                    "message": (
                        f"Múltiplex: {mux_name}\n"
                        f"C/N actual: {cnr_db:.1f} dB (umbral mínimo: {cfg.min_cnr_db:.1f} dB)"
                    ),
                }
            )

        # CC errors spike (delta since previous poll)
        prev_cc = self._last_cc_by_instance.get(instance_name)
        self._last_cc_by_instance[instance_name] = cc_errors_total
        if prev_cc is not None:
            delta_cc = max(0, cc_errors_total - prev_cc)
            if (
                cfg.alert_on_cc_spike
                and delta_cc >= cfg.max_cc_errors
                and self.should_fire(instance_name, "cc_spike", cfg.cooldown_seconds, ts)
            ):
                alerts.append(
                    {
                        "severity": "warning",
                        "event_type": "cc_spike",
                        "instance_name": instance_name,
                        "title": f"Pico de errores CC en {instance_name} (+{delta_cc})",
                        "message": (
                            f"Múltiplex: {mux_name}\n"
                            f"Incremento de errores Continuity Counter: +{delta_cc} (umbral: {cfg.max_cc_errors})"
                        ),
                    }
                )

        return alerts

    def process_telemetry_multiplex(
        self,
        instance_name: str,
        mux_name: str,
        service_status: str,
        reachable: bool,
        has_lock: bool,
        cnr_db: Optional[float],
        total_bitrate_kbps: float,
        cc_errors_total: int,
    ) -> None:
        cfg = self._load_config()
        if not cfg.enabled:
            return
        pending = self.evaluate_multiplex(
            cfg=cfg,
            instance_name=instance_name,
            mux_name=mux_name,
            service_status=service_status,
            reachable=reachable,
            has_lock=has_lock,
            cnr_db=cnr_db,
            total_bitrate_kbps=total_bitrate_kbps,
            cc_errors_total=cc_errors_total,
        )
        for item in pending:
            asyncio.create_task(self.dispatch_alert(cfg=cfg, **item))

    def notify_watchdog_restart(self, instance_name: str, reason: str, ok: bool) -> None:
        cfg = self._load_config()
        if not cfg.enabled or not cfg.alert_on_watchdog_restart:
            return
        asyncio.create_task(
            self.dispatch_alert(
                cfg=cfg,
                severity="warning" if ok else "critical",
                event_type="watchdog_restart",
                instance_name=instance_name,
                title=f"Watchdog reinició {instance_name}",
                message=f"Motivo: {reason}\nResultado: {'Reinicio exitoso' if ok else 'Error al reiniciar'}",
            )
        )

    async def dispatch_alert(
        self,
        cfg: AlertSettings,
        severity: str,
        event_type: str,
        instance_name: str,
        title: str,
        message: str,
    ) -> Dict[str, Any]:
        tg_ok, tg_detail = (False, "Desactivado")
        wh_ok, wh_detail = (False, "Desactivado")

        if cfg.telegram_enabled:
            tg_ok, tg_detail = await _send_telegram(
                cfg.telegram_bot_token, cfg.telegram_chat_id, title, message, severity
            )
        if cfg.webhook_enabled:
            wh_ok, wh_detail = await _send_webhook(
                cfg.webhook_url, severity, event_type, instance_name, title, message
            )

        db = SessionLocal()
        try:
            evt = AlertEvent(
                severity=severity,
                event_type=event_type,
                instance_name=instance_name,
                title=title,
                message=message,
                delivered_telegram=tg_ok,
                delivered_webhook=wh_ok,
            )
            db.add(evt)
            db.commit()

            # Keep latest 300 alert events
            total = db.query(AlertEvent).count()
            if total > 300:
                old_ids = [
                    r[0]
                    for r in db.query(AlertEvent.id)
                    .order_by(AlertEvent.created_at.desc())
                    .offset(300)
                    .all()
                ]
                if old_ids:
                    db.query(AlertEvent).filter(AlertEvent.id.in_(old_ids)).delete(synchronize_session=False)
                    db.commit()
        finally:
            db.close()

        return {
            "telegram": {"ok": tg_ok, "detail": tg_detail},
            "webhook": {"ok": wh_ok, "detail": wh_detail},
        }


alert_manager = AlertManager()
