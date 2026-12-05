"""Journald log snapshot endpoint for MuMuDVB instances."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.models import User
from app.services.systemd_manager import get_journal_logs

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("/{instance}")
def get_logs(
    instance: str,
    lines: int = Query(default=200, ge=10, le=2000),
    level: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
) -> dict:
    try:
        entries = get_journal_logs(instance=instance, lines=lines, level_filter=level)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"instance": instance, "entries": entries}
