"""Bounded AIS snapshot collector for GitHub Actions / GitHub Pages.

This deliberately runs for a finite window; GitHub Actions is not a
permanent WebSocket host.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ais_stream import URL, USER_AGENT, subscription_for_region
from .config import OPENWATERS_API_KEY, REGION


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _float(value: Any):
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _int(value: Any):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def normalize_event(frame: dict, vessels: dict[str, dict]) -> None:
    """Merge one Open Waters v1 event into the latest-per-MMSI snapshot."""
    if not isinstance(frame, dict) or frame.get("type") != "event":
        return
    mmsi = _int(frame.get("mmsi"))
    if not mmsi:
        return
    key = str(mmsi)
    vessel = vessels.setdefault(key, {"mmsi": mmsi})
    body = frame.get("message") or {}
    if not isinstance(body, dict):
        body = {}
    msg_type = str(frame.get("msg_type") or "")
    static = body.get("ShipStaticData") or body.get("StaticDataReport")
    if static is None and msg_type in ("ShipStaticData", "StaticDataReport"):
        static = body
    if isinstance(static, dict):
        report_a = static.get("ReportA") or {}
        report_b = static.get("ReportB") or {}
        name = static.get("Name") or report_a.get("Name") or frame.get("name")
        ship_type = _int(static.get("Type") or static.get("TypeOfShipAndCargo")
                         or report_b.get("ShipType") or frame.get("ship_type"))
        values = {
            "name": name.strip() if isinstance(name, str) and name.strip() else None,
            "ship_type": ship_type,
            "imo": _int(static.get("ImoNumber") or frame.get("imo")),
            "callsign": static.get("CallSign") or report_b.get("CallSign") or frame.get("callsign"),
            "destination": static.get("Destination") or frame.get("destination"),
        }
        vessel.update({k: v for k, v in values.items() if v is not None})

    pos = (body.get("PositionReport") or body.get("StandardClassBPositionReport")
           or body.get("ExtendedClassBPositionReport")
           or body.get("LongRangeAisBroadcastMessage") or body)
    lat = _float(frame.get("lat"))
    lon = _float(frame.get("lon"))
    if lat is None:
        lat = _float(pos.get("Latitude"))
    if lon is None:
        lon = _float(pos.get("Longitude"))
    if lat is None or lon is None:
        return

    vessel.update({
        "lat": lat,
        "lon": lon,
        "sog_kt": _float(frame.get("sog") if frame.get("sog") is not None else pos.get("Sog", body.get("Sog"))),
        "cog": _float(frame.get("cog") if frame.get("cog") is not None else pos.get("Cog", body.get("Cog"))),
        "last_seen": frame.get("time") or frame.get("seen") or utc_now(),
    })
    if frame.get("name") and not vessel.get("name"):
        vessel["name"] = frame["name"]
    if frame.get("ship_type") is not None and vessel.get("ship_type") is None:
        vessel["ship_type"] = _int(frame.get("ship_type"))


async def collect(duration_seconds: int = 210) -> dict:
    """Connect for a bounded period and return a serializable latest snapshot."""
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("Install TankTrack dependencies before collecting") from exc

    started = utc_now()
    vessels: dict[str, dict] = {}
    welcome = None
    error = None
    received = 0
    headers = {"User-Agent": USER_AGENT}
    token = OPENWATERS_API_KEY
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = inspect.signature(websockets.connect).parameters
    header_arg = "additional_headers" if "additional_headers" in params else "extra_headers"
    try:
        async with websockets.connect(
            URL, open_timeout=20, ping_interval=20, ping_timeout=20,
            **{header_arg: headers},
        ) as ws:
            await ws.send(json.dumps({**subscription_for_region(REGION), "snapshot": True}))
            deadline = asyncio.get_running_loop().time() + max(30, duration_seconds)
            while asyncio.get_running_loop().time() < deadline:
                remaining = deadline - asyncio.get_running_loop().time()
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=min(15, max(1, remaining)))
                except asyncio.TimeoutError:
                    continue
                frame = json.loads(raw)
                if not isinstance(frame, dict):
                    continue
                if frame.get("type") == "welcome":
                    welcome = {k: frame.get(k) for k in ("role", "limits")}
                elif frame.get("type") == "error":
                    error = str(frame.get("error") or "provider error")[:300]
                    break
                elif frame.get("type") == "event":
                    received += 1
                    normalize_event(frame, vessels)
    except Exception as exc:  # publish status even when upstream is temporarily unavailable
        error = f"{type(exc).__name__}: {exc}"[:300]

    status = "error" if error else ("live" if vessels else ("connected_no_events" if welcome else "no_connection"))
    ordered = sorted(vessels.values(), key=lambda v: v.get("last_seen", ""), reverse=True)
    return {
        "schema_version": 1,
        "region": "hormuz",
        "region_label": "Strait of Hormuz",
        "source": "Open Waters AIS",
        "source_url": "https://openwaters.io/ais/",
        "generated_at": utc_now(),
        "started_at": started,
        "status": status,
        "connection": welcome,
        "error": error,
        "duration_seconds": duration_seconds,
        "frames_received": received,
        "vessel_count": len(ordered),
        "vessels": ordered,
        "limitations": "AIS reception is incomplete. Anonymous Open Waters access is limited and non-commercial; positions may be delayed or absent.",
    }


async def main() -> None:
    duration = int(os.getenv("TANKTRACK_COLLECTION_SECONDS", "210"))
    output = Path(os.getenv("TANKTRACK_OUTPUT", "site/data/latest.json"))
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = await collect(duration)
    output.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: snapshot[k] for k in ("status", "vessel_count", "frames_received", "error")}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
