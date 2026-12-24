from __future__ import annotations
import asyncio, json, logging
from datetime import datetime, timezone
from .config import AISSTREAM_API_KEY, REGION
from .regions import REGIONS
from .state import process_position, mark_stale, upsert_vessel_meta

log=logging.getLogger("tanktrack.ais")
URL="wss://stream.aisstream.io/v0/stream"

def handle_message(msg, region=REGION):
    meta=msg.get("MetaData") or {}
    body=(msg.get("Message") or {})
    mmsi=meta.get("MMSI")
    if not mmsi: return []
    static=body.get("ShipStaticData") or body.get("StaticDataReport")
    if static:
        typ=static.get("Type") or static.get("TypeOfShipAndCargo")
        upsert_vessel_meta(int(mmsi), (static.get("Name") or meta.get("ShipName") or "").strip() or None,
            int(typ) if typ is not None else None,
            int(static["ImoNumber"]) if static.get("ImoNumber") else None,
            static.get("CallSign"), static.get("Destination"))
        return []
    pos=body.get("PositionReport")
    if not pos: return []
    lat,lon=pos.get("Latitude"),pos.get("Longitude")
    if lat is None or lon is None: return []
    raw=meta.get("time_utc") or meta.get("TimeUtc")
    try:
        clean=raw.replace(" UTC","").rsplit(" +",1)[0].replace(" ","T") if raw else None
        stamp=datetime.fromisoformat(clean).replace(tzinfo=timezone.utc) if clean else datetime.now(timezone.utc)
    except (ValueError,AttributeError): stamp=datetime.now(timezone.utc)
    return process_position(int(mmsi),float(lat),float(lon),
        float(pos["Sog"]) if pos.get("Sog") is not None else None,
        float(pos["Cog"]) if pos.get("Cog") is not None else None,
        stamp,meta.get("ShipName"),None,None,None,region)

async def run_forever():
    if not AISSTREAM_API_KEY: raise RuntimeError("Set AISSTREAM_API_KEY in .env before streaming.")
    try: import websockets
    except ImportError as e: raise RuntimeError("Install project dependencies: pip install -e .") from e
    cfg=REGIONS[REGION]; backoff=1
    while True:
        try:
            async with websockets.connect(URL,ping_interval=20,ping_timeout=20) as ws:
                await ws.send(json.dumps({"APIKey":AISSTREAM_API_KEY,
                    "BoundingBoxes":[cfg["bbox"]],"FilterMessageTypes":["PositionReport","ShipStaticData"]}))
                log.info("AIS stream connected for %s",cfg["label"])
                while True:
                    try:
                        raw=await asyncio.wait_for(ws.recv(),timeout=30)
                    except asyncio.TimeoutError:
                        mark_stale(REGION)
                        continue
                    try:
                        events=handle_message(json.loads(raw),REGION)
                        if events: log.info("events=%s",events)
                    except (ValueError,TypeError,KeyError) as exc:
                        log.warning("Skipping malformed AIS message: %s",exc)
                    mark_stale(REGION)
            backoff=1
        except Exception:
            log.exception("AIS stream interrupted; retrying in %ss",backoff)
            await asyncio.sleep(backoff); backoff=min(backoff*2,60)
