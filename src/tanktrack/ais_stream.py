from __future__ import annotations
import asyncio, inspect, json, logging
from datetime import datetime, timezone
from .config import OPENWATERS_API_KEY, REGION
from .regions import REGIONS
from .state import process_position, mark_stale, upsert_vessel_meta

log = logging.getLogger("tanktrack.ais")
URL = "wss://ais.openwaters.io/v1/stream"
USER_AGENT = "TankTrack/0.2 (https://github.com/varmaabhi47-alt/DarkFleet-AI-)"

def subscription_for_region(region=REGION):
    box = REGIONS[region]["bbox"]
    return {"type": "subscribe", "bbox": [[float(box[0][0]), float(box[0][1]), float(box[1][0]), float(box[1][1])]], "snapshot": True}

def _number(value):
    try: return float(value) if value is not None else None
    except (TypeError, ValueError): return None

def _integer(value):
    try: return int(value) if value not in (None, "") else None
    except (TypeError, ValueError): return None

def _timestamp(value):
    if not value: return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (TypeError, ValueError): return datetime.now(timezone.utc)

def handle_message(msg, region=REGION):
    """Normalize Open Waters v1 events; retain legacy AISStream-envelope parsing for fixtures."""
    if not isinstance(msg, dict): return []
    if msg.get("type") == "event":
        mmsi = _integer(msg.get("mmsi"))
        if not mmsi: return []
        body = msg.get("message") or {}
        if not isinstance(body, dict): body = {}
        msg_type = str(msg.get("msg_type") or "")
        static = body.get("ShipStaticData") or body.get("StaticDataReport")
        if static is None and msg_type in ("ShipStaticData", "StaticDataReport"): static = body
        if static:
            report_a, report_b = static.get("ReportA") or {}, static.get("ReportB") or {}
            name = static.get("Name") or report_a.get("Name") or msg.get("name")
            ship_type = _integer(static.get("Type") or static.get("TypeOfShipAndCargo") or report_b.get("ShipType") or msg.get("ship_type"))
            upsert_vessel_meta(mmsi, (name or "").strip() or None, ship_type,
                _integer(static.get("ImoNumber") or msg.get("imo")),
                static.get("CallSign") or report_b.get("CallSign") or msg.get("callsign"),
                static.get("Destination") or msg.get("destination"))
        lat, lon = _number(msg.get("lat")), _number(msg.get("lon"))
        pos = (body.get("PositionReport") or body.get("StandardClassBPositionReport")
               or body.get("ExtendedClassBPositionReport") or body.get("LongRangeAisBroadcastMessage") or body)
        if lat is None or lon is None:
            lat, lon = _number(pos.get("Latitude")), _number(pos.get("Longitude"))
        if lat is None or lon is None: return []
        return process_position(mmsi, lat, lon, _number(pos.get("Sog")), _number(pos.get("Cog")),
            _timestamp(msg.get("time") or msg.get("seen")), msg.get("name"),
            _integer(msg.get("ship_type")), _integer(msg.get("imo")), msg.get("destination"), region)

    meta, body = msg.get("MetaData") or {}, msg.get("Message") or {}
    mmsi = _integer(meta.get("MMSI"))
    if not mmsi: return []
    static = body.get("ShipStaticData") or body.get("StaticDataReport")
    if static:
        typ = static.get("Type") or static.get("TypeOfShipAndCargo")
        upsert_vessel_meta(mmsi, (static.get("Name") or meta.get("ShipName") or "").strip() or None,
            _integer(typ), _integer(static.get("ImoNumber")), static.get("CallSign"), static.get("Destination"))
        return []
    pos = body.get("PositionReport") or body.get("StandardClassBPositionReport") or body.get("ExtendedClassBPositionReport")
    if not pos: return []
    lat, lon = _number(pos.get("Latitude")), _number(pos.get("Longitude"))
    if lat is None or lon is None: return []
    return process_position(mmsi, lat, lon, _number(pos.get("Sog")), _number(pos.get("Cog")),
        _timestamp(meta.get("time_utc") or meta.get("TimeUtc")), meta.get("ShipName"), None, None, None, region)

async def run_forever():
    try: import websockets
    except ImportError as exc: raise RuntimeError("Install project dependencies: pip install -e .") from exc
    parameters = inspect.signature(websockets.connect).parameters
    header_name = "additional_headers" if "additional_headers" in parameters else "extra_headers"
    headers = {"User-Agent": USER_AGENT}
    if OPENWATERS_API_KEY: headers["Authorization"] = f"Bearer {OPENWATERS_API_KEY}"
    cfg, backoff = REGIONS[REGION], 2
    while True:
        try:
            async with websockets.connect(URL, ping_interval=20, ping_timeout=20, **{header_name: headers}) as ws:
                await ws.send(json.dumps(subscription_for_region(REGION)))
                log.info("Connected to Open Waters AIS for %s%s", cfg["label"], " with optional personal token" if OPENWATERS_API_KEY else " anonymously")
                backoff = 2
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=90)
                    try:
                        frame = json.loads(raw)
                        frame_type = frame.get("type") if isinstance(frame, dict) else None
                        if frame_type == "welcome": log.info("Open Waters tier=%s limits=%s", frame.get("role"), frame.get("limits"))
                        elif frame_type == "error": log.warning("Open Waters stream error: %s", frame.get("error"))
                        elif frame_type == "event":
                            events = handle_message(frame, REGION)
                            if events: log.info("events=%s", events)
                    except (ValueError, TypeError, KeyError) as exc:
                        log.warning("Skipping malformed AIS message: %s", exc)
                    mark_stale(REGION)
        except Exception:
            log.exception("Open Waters AIS stream interrupted; retrying in %ss", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
