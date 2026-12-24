from __future__ import annotations
import asyncio, json, logging
from datetime import datetime, timezone
from .config import AISSTREAM_API_KEY, REGION
from .regions import REGIONS
from .state import process_position, mark_stale

log=logging.getLogger("tanktrack.ais")
URL="wss://stream.aisstream.io/v0/stream"

def ship_category(code):
    if code is None: return "unknown"
    if 80 <= code <= 89: return "tanker"
    if 70 <= code <= 79: return "cargo"
    if 60 <= code <= 69: return "passenger"
    if 30 <= code <= 39: return "fishing"
    return "other"

def handle_message(msg, region=REGION):
    meta=msg.get("MetaData") or {}
    body=(msg.get("Message") or {}).get("PositionReport") or {}
    mmsi=meta.get("MMSI") or body.get("UserID")
    lat,lon=body.get("Latitude"),body.get("Longitude")
    if not mmsi or lat is None or lon is None: return []
    raw=meta.get("time_utc") or meta.get("TimeUtc")
    try: stamp=datetime.fromisoformat(raw.replace(" UTC","").replace(" +0000","").replace(" ","T")) if raw else datetime.now(timezone.utc)
    except (ValueError,AttributeError): stamp=datetime.now(timezone.utc)
    return process_position(int(mmsi),float(lat),float(lon),
        float(body["Sog"]) if body.get("Sog") is not None else None,
        float(body["Cog"]) if body.get("Cog") is not None else None,
        stamp,meta.get("ShipName"),body.get("Type"),body.get("ImoNumber"),
        body.get("Destination"),region)

async def run_forever():
    if not AISSTREAM_API_KEY: raise RuntimeError("Set AISSTREAM_API_KEY in .env before streaming.")
    try: import websockets
    except ImportError as e: raise RuntimeError("Install project dependencies: pip install -e .") from e
    cfg=REGIONS[REGION]; backoff=1
    while True:
        try:
            async with websockets.connect(URL,ping_interval=20,ping_timeout=20) as ws:
                await ws.send(json.dumps({"APIKey":AISSTREAM_API_KEY,
                    "BoundingBoxes":[cfg["bbox"]],"FilterMessageTypes":["PositionReport"]}))
                log.info("AIS stream connected for %s",cfg["label"])
                async for raw in ws:
                    try:
                        msg=json.loads(raw)
                        events=handle_message(msg,REGION)
                        if events: log.info("events=%s",events)
                    except (ValueError,TypeError,KeyError) as exc:
                        log.warning("Skipping malformed AIS message: %s",exc)
                    mark_stale(REGION)
            backoff=1
        except Exception:
            log.exception("AIS stream interrupted; retrying in %ss",backoff)
            await asyncio.sleep(backoff); backoff=min(backoff*2,60)
