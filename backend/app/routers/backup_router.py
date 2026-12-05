"""Full headend JSON Backup & Restore endpoints."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import User
from app.schemas import BackupImportRequest
from app.services.backup_manager import export_full_backup, import_full_backup

router = APIRouter(prefix="/api/backup", tags=["backup"])


@router.get("/export")
def export_backup(
    download: bool = False,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = export_full_backup(db)
    if download:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False),
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="openheadend-backup-{stamp}.json"'
            },
        )
    return data


@router.post("/import")
def import_backup(
    payload: BackupImportRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        stats = import_full_backup(
            db=db,
            backup=payload.backup,
            write_configs=payload.write_configs,
            restart_services=payload.restart_services,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "stats": stats,
        "message": (
            f"Respaldo restaurado: {stats['adapters_restored']} adaptadores, "
            f"{stats['multiplexes_restored']} múltiplex, {stats['channels_restored']} canales."
        ),
    }
