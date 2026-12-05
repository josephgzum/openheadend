"""EPG DVB EIT Harvester and XMLTV (/api/epg/guide.xml) endpoints."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Channel, EpgProgram, User
from app.services.epg_extractor import build_xmltv, harvest_all_multiplexes

router = APIRouter(prefix="/api/epg", tags=["epg"])


@router.get("/guide.xml")
def get_xmltv_guide(db: Session = Depends(get_db)) -> Response:
    """Public XMLTV EPG feed ready to import into XUI, Xtream UI, Jellyfin, Emby, or VLC."""
    xml_content = build_xmltv(db)
    return Response(
        content=xml_content,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="openheadend_epg.xml"'},
    )


@router.get("/programs")
def list_epg_programs(
    multiplex_id: Optional[int] = Query(default=None),
    sid: Optional[int] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    q = db.query(EpgProgram).filter(EpgProgram.stop_utc >= cutoff)
    if multiplex_id is not None:
        q = q.filter(EpgProgram.multiplex_id == multiplex_id)
    if sid is not None:
        q = q.filter(EpgProgram.sid == sid)
    rows = q.order_by(EpgProgram.start_utc.asc()).limit(limit).all()

    ch_map = {
        (c.multiplex_id, c.sid): (c.custom_name or c.name)
        for c in db.query(Channel).all()
    }

    return {
        "total": len(rows),
        "programs": [
            {
                "id": r.id,
                "multiplex_id": r.multiplex_id,
                "sid": r.sid,
                "channel_name": ch_map.get((r.multiplex_id, r.sid), f"SID {r.sid}"),
                "tvg_id": f"openheadend-{r.multiplex_id}-{r.sid}",
                "event_id": r.event_id,
                "start_utc": r.start_utc.isoformat(),
                "stop_utc": r.stop_utc.isoformat(),
                "language": r.language,
                "title": r.title,
                "description": r.description,
            }
            for r in rows
        ],
    }


@router.post("/refresh")
async def refresh_epg(
    duration: float = Query(default=4.5, ge=2.0, le=15.0),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Trigger immediate DVB EIT EPG harvest from active HTTP-enabled multiplexes."""
    return await harvest_all_multiplexes(db, duration_sec=duration)
