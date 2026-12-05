"""WebSocket endpoints for live telemetry, dvbv5-scan output, and journalctl log tailing."""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth import authenticate_websocket
from app.database import SessionLocal
from app.services.scanner import scan_manager
from app.services.systemd_manager import stream_journal_logs
from app.services.telemetry import telemetry_manager

router = APIRouter(tags=["websockets"])


def _ws_auth(websocket: WebSocket) -> bool:
    db = SessionLocal()
    try:
        return authenticate_websocket(websocket, db) is not None
    finally:
        db.close()


@router.websocket("/ws/telemetry")
async def ws_telemetry(websocket: WebSocket) -> None:
    if not _ws_auth(websocket):
        await websocket.close(code=4401, reason="Unauthorized")
        return

    await websocket.accept()
    queue = telemetry_manager.subscribe()
    try:
        while True:
            try:
                snapshot = await asyncio.wait_for(queue.get(), timeout=15.0)
                await websocket.send_json(snapshot)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        pass
    finally:
        telemetry_manager.unsubscribe(queue)


@router.websocket("/ws/scanner/{job_id}")
async def ws_scanner(websocket: WebSocket, job_id: int) -> None:
    if not _ws_auth(websocket):
        await websocket.close(code=4401, reason="Unauthorized")
        return

    await websocket.accept()
    queue = scan_manager.subscribe(job_id)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=20.0)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        pass
    finally:
        scan_manager.unsubscribe(job_id, queue)


@router.websocket("/ws/logs/{instance}")
async def ws_logs(websocket: WebSocket, instance: str) -> None:
    if not _ws_auth(websocket):
        await websocket.close(code=4401, reason="Unauthorized")
        return

    await websocket.accept()
    try:
        async for entry in stream_journal_logs(instance=instance, tail_lines=120):
            await websocket.send_json(entry)
    except ValueError as exc:
        await websocket.send_json({"level": "ERRO", "line": str(exc)})
    except WebSocketDisconnect:
        pass
