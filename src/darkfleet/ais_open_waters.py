"""Bounded Open Waters AIS collector with strict provenance and freshness rules.

This connector is an opt-in, regional test client. It does not claim worldwide
coverage, does not treat synthesized/cache events as direct reception, and
never promotes a static message's cached coordinates into a fresh position.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

STREAM_URL = "wss://ais.openwaters.io/v1/stream"
SOURCE_URL = "https://openwaters.io/api/ais/"
POSITION_TYPES = {
    "PositionReport",
    "StandardClassBPositionReport",
    "ExtendedClassBPositionReport",
    "LongRangeAisBroadcastMessage",
}
MAX_ANONYMOUS_AREA_SQ_DEGREES = 100.0
MAX_DURATION_SECONDS = 180
USER_AGENT = "DarkFleet-AI/0.1 (https://github.com/varmaabhi47-alt/DarkFleet-AI-)"


def validate_bbox(bbox: list[float]) -> float:
    """Validate [minLat, minLon, maxLat, maxLon] and return square degrees."""
    if len(bbox) != 4 or not all(math.isfinite(float(x)) for x in bbox):
        raise ValueError("bbox must contain four finite numbers")
    min_lat, min_lon, max_lat, max_lon = map(float, bbox)
    if not (-90 <= min_lat < max_lat <= 90):
        raise ValueError("bbox latitude bounds are invalid")
    if not (-180 <= min_lon < max_lon <= 180):
        raise ValueError("bbox longitude bounds are invalid")
    area = (max_lat - min_lat) * (max_lon - min_lon)
    if area > MAX_ANONYMOUS_AREA_SQ_DEGREES:
        raise ValueError(
            f"anonymous Open Waters area limit is 100 square degrees; bbox is {area:.3f}"
        )
    return area


def event_to_observation(event: Mapping[str, Any], *, received_at: str | None = None) -> dict[str, Any] | None:
    """Convert only direct, actual position reports into the existing AIS schema."""
    if event.get("type") != "event":
        return None
    if event.get("synthesized") is not False:
        return None
    if event.get("msg_type") not in POSITION_TYPES:
        return None

    mmsi = event.get("mmsi")
    lat, lon = event.get("lat"), event.get("lon")
    timestamp = event.get("time")
    if isinstance(mmsi, bool) or not isinstance(mmsi, int) or not 100000000 <= mmsi <= 999999999:
        return None
    if isinstance(lat, bool) or isinstance(lon, bool):
        return None
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if not isinstance(timestamp, str) or not timestamp.strip():
        return None
    source = str(event.get("source") or "unknown")
    station = str(event.get("station") or "unknown")
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    observation = {
        "mmsi": str(mmsi),
        "timestamp": timestamp,
        "received_at": received_at or datetime.now(timezone.utc).isoformat(),
        "latitude": lat,
        "longitude": lon,
        "sog": message.get("Sog", message.get("SOG")),
        "cog": message.get("Cog", message.get("COG")),
        "heading": message.get("TrueHeading", message.get("Heading")),
        "imo": message.get("ImoNumber", message.get("IMO")),
        "vessel_name": message.get("Name", message.get("ShipName")),
        "navigation_status": message.get("NavigationalStatus"),
        "source_id": f"open_waters:{source}/{station}",
        "source_url": SOURCE_URL,
        "source_record_id": f"{event.get('id') or 'no-id'}:{timestamp}",
        "message_type": event.get("msg_type"),
        "provider_source": source,
        "provider_station": station,
        "synthesized": False,
        "direct_reception": True,
        "provider_event_time": timestamp,
        "provider_event_id": event.get("id"),
        "channel": event.get("channel"),
    }
    return observation


async def collect(
    *,
    bbox: list[float],
    duration_seconds: int,
    output_path: Path,
    max_events: int = 5000,
    normalized_output_path: Path | None = None,
) -> dict[str, Any]:
    """Collect a bounded anonymous regional stream and write audit JSONL."""
    area = validate_bbox(bbox)
    if not 1 <= duration_seconds <= MAX_DURATION_SECONDS:
        raise ValueError(f"duration_seconds must be between 1 and {MAX_DURATION_SECONDS}")
    if not 1 <= max_events <= 50000:
        raise ValueError("max_events must be between 1 and 50000")

    try:
        from websockets.asyncio.client import connect
    except ImportError as exc:
        raise RuntimeError("Install the optional dependency: pip install -e '.[ais-live]'") from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    normalized_output_path = normalized_output_path or output_path.with_name("open_waters_ais_positions.jsonl")
    normalized_output_path.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    counts = {"frames": 0, "events": 0, "position_reports": 0,
              "accepted_positions": 0, "synthesized_skipped": 0,
              "static_or_nonposition_skipped": 0, "provider_errors": 0}
    welcome: dict[str, Any] = {}
    errors: list[str] = []
    deadline = asyncio.get_running_loop().time() + duration_seconds

    with output_path.open("w", encoding="utf-8") as handle, normalized_output_path.open("w", encoding="utf-8") as normalized_handle:
        async with connect(
            STREAM_URL,
            additional_headers={"User-Agent": USER_AGENT},
            open_timeout=15,
            close_timeout=5,
            ping_interval=20,
            ping_timeout=20,
            max_size=1024 * 1024,
        ) as websocket:
            await websocket.send(json.dumps({
                "type": "subscribe",
                "bbox": [[float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])]],
                "snapshot": True,
            }))
            while asyncio.get_running_loop().time() < deadline and counts["events"] < max_events:
                remaining = deadline - asyncio.get_running_loop().time()
                try:
                    frame = await asyncio.wait_for(websocket.recv(), timeout=max(0.1, remaining))
                except asyncio.TimeoutError:
                    break
                counts["frames"] += 1
                try:
                    event = json.loads(frame)
                except (TypeError, json.JSONDecodeError):
                    errors.append("non_json_frame")
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("type") == "welcome":
                    welcome = event
                    continue
                if event.get("type") == "error":
                    counts["provider_errors"] += 1
                    errors.append(str(event.get("error", "provider_error"))[:300])
                    continue
                if event.get("type") != "event":
                    continue
                counts["events"] += 1
                if event.get("synthesized") is True:
                    counts["synthesized_skipped"] += 1
                elif event.get("msg_type") in POSITION_TYPES:
                    counts["position_reports"] += 1
                else:
                    counts["static_or_nonposition_skipped"] += 1

                received_at = datetime.now(timezone.utc).isoformat()
                observation = event_to_observation(event, received_at=received_at)
                record = {
                    "record_type": "provider_event",
                    "retrieved_at": received_at,
                    "provider": "open_waters_ais",
                    "event": event,
                    "normalized_position": observation,
                }
                handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                if observation:
                    normalized_handle.write(json.dumps(observation, ensure_ascii=False, separators=(",", ":")) + "\n")
                    counts["accepted_positions"] += 1
                if counts["events"] % 100 == 0:
                    handle.flush()
                    normalized_handle.flush()

    finished = datetime.now(timezone.utc)
    return {
        "status": "completed_with_provider_errors" if errors else "completed",
        "source": "Open Waters AIS anonymous stream",
        "source_url": SOURCE_URL,
        "stream_url": STREAM_URL,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 2),
        "subscription_bbox_min_lat_min_lon_max_lat_max_lon": bbox,
        "subscription_area_square_degrees": round(area, 4),
        "provider_welcome": welcome,
        "counts": counts,
        "errors": errors,
        "output_file": str(output_path),
        "normalized_positions_file": str(normalized_output_path),
        "notice": (
            "Regional bounded sample only; not worldwide coverage. Anonymous access is for "
            "non-commercial use. Only non-synthesized position-report events become fresh "
            "observations. Static messages and cached coordinates do not update position time. "
            "AIS is unverified source-reported data; gaps do not prove intentional disabling."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bbox", required=True, help="minLat,minLon,maxLat,maxLon")
    parser.add_argument("--duration-seconds", type=int, default=60)
    parser.add_argument("--max-events", type=int, default=5000)
    parser.add_argument("--output", default="data/processed/open_waters_ais_sample.jsonl")
    parser.add_argument("--normalized-output", default="data/processed/open_waters_ais_positions.jsonl")
    parser.add_argument("--status-output", default="data/processed/open_waters_ais_status.json")
    args = parser.parse_args()
    try:
        bbox = [float(part.strip()) for part in args.bbox.split(",")]
        status = asyncio.run(collect(
            bbox=bbox,
            duration_seconds=args.duration_seconds,
            output_path=Path(args.output),
            normalized_output_path=Path(args.normalized_output),
            max_events=args.max_events,
        ))
    except Exception as exc:
        status = {
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "source": "Open Waters AIS anonymous stream",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "notice": "No live-feed result is claimed when collection fails.",
        }
        print(json.dumps(status, indent=2))
        Path(args.status_output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.status_output).write_text(json.dumps(status, indent=2) + "\\n", encoding="utf-8")
        return 1
    Path(args.status_output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.status_output).write_text(json.dumps(status, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(status, indent=2))
    return 0 if status["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
