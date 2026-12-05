"""NOC Alerts (Telegram / Webhook), 24h Telemetry History, and Prometheus /metrics endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AlertEvent, Multiplex, User
from app.schemas import AlertEventOut, AlertSettings
from app.services.alerts import alert_manager, get_alert_settings, save_alert_settings
from app.services.metrics_history import metrics_history, render_prometheus_metrics
from app.services.telemetry import telemetry_manager

router = APIRouter(tags=["alerts-metrics"])


@router.get("/api/alerts/settings", response_model=AlertSettings)
def read_alert_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertSettings:
    return get_alert_settings(db)


@router.put("/api/alerts/settings", response_model=AlertSettings)
def update_alert_settings(
    payload: AlertSettings,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertSettings:
    return save_alert_settings(db, payload)


@router.post("/api/alerts/test")
async def send_test_alert(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    cfg = get_alert_settings(db)
    if not cfg.telegram_enabled and not cfg.webhook_enabled:
        raise HTTPException(
            status_code=400,
            detail="Active Telegram o Webhook y guarde la configuración antes de enviar una prueba.",
        )
    result = await alert_manager.dispatch_alert(
        cfg=cfg,
        severity="info",
        event_type="test",
        instance_name="system",
        title="Prueba de Notificación",
        message="Esta es una alerta de prueba desde OpenHeadend NOC.",
    )
    return {"ok": True, "delivery": result}


@router.get("/api/alerts/events", response_model=List[AlertEventOut])
def list_alert_events(
    limit: int = Query(default=80, ge=1, le=300),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AlertEvent]:
    return (
        db.query(AlertEvent)
        .order_by(AlertEvent.created_at.desc())
        .limit(limit)
        .all()
    )


@router.delete("/api/alerts/events")
def clear_alert_events(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    deleted = db.query(AlertEvent).delete()
    db.commit()
    return {"ok": True, "deleted": deleted}


@router.get("/api/metrics/history/{mux_id}")
def get_multiplex_history(
    mux_id: int,
    hours: int = Query(default=24, ge=1, le=24),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    mux = db.query(Multiplex).filter(Multiplex.id == mux_id).first()
    if not mux:
        raise HTTPException(status_code=404, detail="Múltiplex no encontrado.")
    points = metrics_history.query_history(db, multiplex_id=mux_id, hours=hours)
    return {
        "multiplex_id": mux.id,
        "name": mux.name,
        "instance_name": mux.instance_name,
        "delivery_system": mux.delivery_system,
        "freq": mux.freq,
        "hours": hours,
        "points": points,
    }


@router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics() -> PlainTextResponse:
    """Prometheus exposition endpoint for Grafana / Zabbix / Prometheus scrapers."""
    snap = telemetry_manager.get_latest_snapshot()
    if not snap:
        snap = await telemetry_manager.collect_once()
    return PlainTextResponse(
        content=render_prometheus_metrics(snap),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
