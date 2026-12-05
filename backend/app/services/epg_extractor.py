"""Pure-Python DVB EIT (PID 0x0012) MPEG-TS parser, EPG harvester, and XMLTV exporter."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

import httpx
from sqlalchemy.orm import Session

from app.models import Channel, EpgProgram, Multiplex
from app.services.systemd_manager import get_service_status

EIT_PID = 0x0012
TS_PACKET_SIZE = 188
VALID_EIT_TABLES = {0x4E, *range(0x50, 0x60)}


def _bcd_byte(b: int) -> int:
    return ((b >> 4) & 0x0F) * 10 + (b & 0x0F)


def mjd_bcd_to_datetime(raw5: bytes) -> Optional[datetime]:
    """Decode 5-byte DVB MJD + BCD UTC timestamp (ETSI EN 300 468 Annex C)."""
    if len(raw5) < 5:
        return None
    mjd = (raw5[0] << 8) | raw5[1]
    if mjd == 0 or mjd == 0xFFFF:
        return None
    hour = _bcd_byte(raw5[2])
    minute = _bcd_byte(raw5[3])
    second = _bcd_byte(raw5[4])
    if hour > 23 or minute > 59 or second > 59:
        return None

    y_prime = int((mjd - 15078.2) / 365.25)
    m_prime = int((mjd - 14956.1 - int(y_prime * 365.25)) / 30.6001)
    day = mjd - 14956 - int(y_prime * 365.25) - int(m_prime * 30.6001)
    k = 1 if m_prime in (14, 15) else 0
    year = 1900 + y_prime + k
    month = m_prime - 1 - k * 12

    try:
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None


def bcd_duration_to_seconds(raw3: bytes) -> int:
    """Decode 3-byte DVB BCD duration (HH:MM:SS) to total seconds."""
    if len(raw3) < 3:
        return 0
    return _bcd_byte(raw3[0]) * 3600 + _bcd_byte(raw3[1]) * 60 + _bcd_byte(raw3[2])


def decode_dvb_text(raw: bytes) -> str:
    """Decode a DVB-SI / ISDB-T text string respecting leading character table selector byte."""
    if not raw:
        return ""
    first = raw[0]
    encoding = "iso-8859-1"
    data = raw

    if first == 0x15:
        encoding = "utf-8"
        data = raw[1:]
    elif first == 0x10 and len(raw) >= 3:
        code = (raw[1] << 8) | raw[2]
        encoding = f"iso-8859-{code}" if 1 <= code <= 15 else "iso-8859-1"
        data = raw[3:]
    elif 0x01 <= first <= 0x0B:
        encoding = f"iso-8859-{first + 4}"
        data = raw[1:]
    elif first < 0x20:
        data = raw[1:]

    # Strip DVB control codes (0x86/0x87 emphasis, 0x8A CR/LF)
    cleaned = bytearray()
    for byte in data:
        if byte == 0x8A:
            cleaned.append(0x20)
        elif 0x80 <= byte <= 0x9F:
            continue
        else:
            cleaned.append(byte)

    try:
        return bytes(cleaned).decode(encoding, errors="replace").strip()
    except LookupError:
        return bytes(cleaned).decode("latin-1", errors="replace").strip()


def parse_eit_section(section: bytes) -> List[Dict[str, Any]]:
    """Parse one complete DVB EIT PSI section into normalized program event dicts."""
    if len(section) < 18:
        return []
    table_id = section[0]
    if table_id not in VALID_EIT_TABLES:
        return []

    section_length = ((section[1] & 0x0F) << 8) | section[2]
    end_pos = min(len(section), 3 + section_length - 4)  # exclude 4-byte CRC32
    if end_pos <= 14:
        return []

    service_id = (section[3] << 8) | section[4]
    events: List[Dict[str, Any]] = []
    pos = 14

    while pos + 12 <= end_pos:
        event_id = (section[pos] << 8) | section[pos + 1]
        start_dt = mjd_bcd_to_datetime(section[pos + 2 : pos + 7])
        duration_sec = bcd_duration_to_seconds(section[pos + 7 : pos + 10])
        desc_loop_len = ((section[pos + 10] & 0x0F) << 8) | section[pos + 11]
        pos += 12

        desc_end = min(end_pos, pos + desc_loop_len)
        title = ""
        short_text = ""
        ext_parts: List[str] = []
        lang = "spa"

        dpos = pos
        while dpos + 2 <= desc_end:
            tag = section[dpos]
            dlen = section[dpos + 1]
            dpos += 2
            if dpos + dlen > desc_end:
                break
            ddata = section[dpos : dpos + dlen]
            dpos += dlen

            if tag == 0x4D and len(ddata) >= 5:
                # short_event_descriptor
                lang_raw = ddata[0:3].decode("ascii", errors="ignore").strip().lower()
                if lang_raw:
                    lang = lang_raw
                name_len = ddata[3]
                name_end = min(len(ddata), 4 + name_len)
                title = decode_dvb_text(ddata[4:name_end])
                if name_end < len(ddata):
                    text_len = ddata[name_end]
                    short_text = decode_dvb_text(ddata[name_end + 1 : name_end + 1 + text_len])
            elif tag == 0x4E and len(ddata) >= 6:
                # extended_event_descriptor
                items_len = ddata[4]
                txt_len_idx = 5 + items_len
                if txt_len_idx < len(ddata):
                    txt_len = ddata[txt_len_idx]
                    part = decode_dvb_text(ddata[txt_len_idx + 1 : txt_len_idx + 1 + txt_len])
                    if part:
                        ext_parts.append(part)

        pos = desc_end

        if start_dt and duration_sec > 0 and title:
            stop_dt = start_dt + timedelta(seconds=duration_sec)
            desc = " ".join(p for p in [short_text, "".join(ext_parts)] if p).strip()
            events.append(
                {
                    "sid": service_id,
                    "event_id": event_id,
                    "start_utc": start_dt,
                    "stop_utc": stop_dt,
                    "language": lang[:8] or "spa",
                    "title": title[:255],
                    "description": desc,
                }
            )

    return events


def extract_eit_from_ts_bytes(ts_data: bytes) -> List[Dict[str, Any]]:
    """Scan raw 188-byte MPEG-TS buffer, reassemble PID 0x0012 sections, and parse EIT events."""
    events_by_key: Dict[tuple, Dict[str, Any]] = {}
    if not ts_data or len(ts_data) < TS_PACKET_SIZE:
        return []

    # Find first 0x47 sync byte aligned with subsequent packet
    offset = 0
    limit = len(ts_data) - TS_PACKET_SIZE
    while offset <= limit and ts_data[offset] != 0x47:
        offset += 1

    sec_buf = bytearray()
    expected_len = 0

    def _flush_buffer() -> None:
        nonlocal sec_buf, expected_len
        if expected_len > 0 and len(sec_buf) >= expected_len:
            for ev in parse_eit_section(bytes(sec_buf[:expected_len])):
                events_by_key[(ev["sid"], ev["event_id"])] = ev
        sec_buf = bytearray()
        expected_len = 0

    while offset + TS_PACKET_SIZE <= len(ts_data):
        if ts_data[offset] != 0x47:
            offset += 1
            continue
        pkt = ts_data[offset : offset + TS_PACKET_SIZE]
        offset += TS_PACKET_SIZE

        pid = ((pkt[1] & 0x1F) << 8) | pkt[2]
        if pid != EIT_PID:
            continue

        pusi = (pkt[1] & 0x40) != 0
        afc = (pkt[3] >> 4) & 0x03
        if afc in (0, 2):
            continue  # no payload
        payload_start = 4
        if afc == 3:
            af_len = pkt[4]
            payload_start = 5 + af_len
        if payload_start >= TS_PACKET_SIZE:
            continue

        payload = pkt[payload_start:]
        if pusi:
            ptr = payload[0]
            body_start = 1 + ptr
            if ptr > 0 and expected_len > 0:
                sec_buf.extend(payload[1 : 1 + ptr])
                _flush_buffer()
            else:
                sec_buf = bytearray()
                expected_len = 0
            if body_start + 3 <= len(payload):
                sec_buf.extend(payload[body_start:])
                if len(sec_buf) >= 3:
                    expected_len = 3 + (((sec_buf[1] & 0x0F) << 8) | sec_buf[2])
                    if len(sec_buf) >= expected_len:
                        _flush_buffer()
        elif expected_len > 0:
            sec_buf.extend(payload)
            if len(sec_buf) >= expected_len:
                _flush_buffer()

    return list(events_by_key.values())


async def harvest_epg_from_http_stream(url: str, duration_sec: float = 5.0, max_bytes: int = 8 * 1024 * 1024) -> List[Dict[str, Any]]:
    """Read a short slice of a live local MuMuDVB HTTP TS stream and extract EIT events."""
    buf = bytearray()
    deadline = asyncio.get_running_loop().time() + duration_sec
    timeout = httpx.Timeout(connect=3.0, read=duration_sec + 1.0, write=3.0, pool=3.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("GET", url) as resp:
                if resp.status_code != 200:
                    return []
                async for chunk in resp.aiter_bytes(chunk_size=188 * 64):
                    buf.extend(chunk)
                    if len(buf) >= max_bytes or asyncio.get_running_loop().time() >= deadline:
                        break
    except Exception:
        pass
    return extract_eit_from_ts_bytes(bytes(buf))


async def harvest_all_multiplexes(db: Session, duration_sec: float = 4.5) -> Dict[str, Any]:
    """Harvest DVB EIT EPG events from all active HTTP-enabled multiplexes and persist in SQLite."""
    multiplexes = db.query(Multiplex).filter(Multiplex.enabled.is_(True), Multiplex.unicast.is_(True)).all()
    tasks = []
    mux_meta = []

    for mux in multiplexes:
        svc = await asyncio.to_thread(get_service_status, mux.instance_name)
        if svc.get("status") != "active":
            continue
        ch = db.query(Channel).filter(Channel.multiplex_id == mux.id).order_by(Channel.id.asc()).first()
        if not ch:
            continue
        url = f"http://127.0.0.1:{mux.port_http}/bysid/{ch.sid}"
        tasks.append(harvest_epg_from_http_stream(url, duration_sec=duration_sec))
        mux_meta.append(mux)

    harvested_lists = await asyncio.gather(*tasks) if tasks else []
    saved = 0

    for mux, events in zip(mux_meta, harvested_lists):
        for ev in events:
            existing = (
                db.query(EpgProgram)
                .filter(
                    EpgProgram.multiplex_id == mux.id,
                    EpgProgram.sid == ev["sid"],
                    EpgProgram.event_id == ev["event_id"],
                )
                .first()
            )
            if existing:
                existing.start_utc = ev["start_utc"]
                existing.stop_utc = ev["stop_utc"]
                existing.language = ev["language"]
                existing.title = ev["title"]
                existing.description = ev["description"]
            else:
                db.add(
                    EpgProgram(
                        multiplex_id=mux.id,
                        sid=ev["sid"],
                        event_id=ev["event_id"],
                        start_utc=ev["start_utc"],
                        stop_utc=ev["stop_utc"],
                        language=ev["language"],
                        title=ev["title"],
                        description=ev["description"],
                    )
                )
            saved += 1

    # Prune expired EPG events older than 2 hours
    cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
    db.query(EpgProgram).filter(EpgProgram.stop_utc < cutoff).delete(synchronize_session=False)
    db.commit()

    return {
        "ok": True,
        "multiplexes_scanned": len(mux_meta),
        "events_extracted": saved,
        "note": (
            "Si obtuvo 0 eventos, asegúrese de activar sort_eit=1 en sus múltiplex para que MuMuDVB incluya el PID EIT (0x0012)."
            if saved == 0 and len(mux_meta) > 0
            else ""
        ),
    }


def _fmt_xmltv_time(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y%m%d%H%M%S +0000")


def build_xmltv(db: Session) -> str:
    """Build standard XMLTV guide matching tvg-id='openheadend-{mux_id}-{sid}' from master.m3u."""
    channels = (
        db.query(Channel)
        .filter(Channel.enabled.is_(True))
        .order_by(Channel.multiplex_id.asc(), Channel.sort_order.asc(), Channel.sid.asc())
        .all()
    )
    cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
    programs = (
        db.query(EpgProgram)
        .filter(EpgProgram.stop_utc >= cutoff)
        .order_by(EpgProgram.start_utc.asc())
        .all()
    )

    lines: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<tv generator-info-name="OpenHeadend" generator-info-url="https://github.com/josephgzum/openheadend">',
    ]

    for ch in channels:
        ch_id = f"openheadend-{ch.multiplex_id}-{ch.sid}"
        display = escape((ch.custom_name or ch.name or f"SID {ch.sid}").strip())
        lines.append(f'  <channel id="{escape(ch_id)}">')
        lines.append(f"    <display-name>{display}</display-name>")
        if ch.tvg_logo:
            lines.append(f'    <icon src="{escape(ch.tvg_logo.strip())}" />')
        lines.append("  </channel>")

    for prog in programs:
        ch_id = f"openheadend-{prog.multiplex_id}-{prog.sid}"
        lang = escape(prog.language or "spa")
        lines.append(
            f'  <programme start="{_fmt_xmltv_time(prog.start_utc)}" '
            f'stop="{_fmt_xmltv_time(prog.stop_utc)}" channel="{escape(ch_id)}">'
        )
        lines.append(f'    <title lang="{lang}">{escape(prog.title)}</title>')
        if prog.description:
            lines.append(f'    <desc lang="{lang}">{escape(prog.description)}</desc>')
        lines.append("  </programme>")

    lines.append("</tv>")
    return "\n".join(lines) + "\n"
