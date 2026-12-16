"""Optional Pelyr OPEN-AIS stream adapter with strict limits and licence provenance."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

STREAM_URL = "wss://stream.pelyr.com/v1/stream"
SOURCE_URL = "https://dashboard.pelyr.com/en/docs/stream/protocol/"
EARTH_RADIUS_KM = 6371.0088
POSITION_MESSAGE_TYPES = [1, 2, 3, 18, 19]
MAX_DURATION_SECONDS = 3600


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def validate_bbox_km2(bbox: Sequence[float]) -> float:
    """Validate Pelyr west,south,east,north and return spherical area in km²."""
    if len(bbox) != 4:
        raise ValueError("bbox must contain west,south,east,north")
    west, south, east, north = map(float, bbox)
    if not all(math.isfinite(v) for v in (west, south, east, north)):
        raise ValueError("bbox values must be finite")
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise ValueError("longitude bounds must be within -180..180")
    if not (-90 <= south < north <= 90):
        raise ValueError("latitude bounds are invalid")
    delta_lon = east - west if west <= east else 360 - west + east
    if delta_lon <= 0:
        raise ValueError("longitude span must be positive")
    return EARTH_RADIUS_KM**2 * math.radians(delta_lon) * (
        math.sin(math.radians(north)) - math.sin(math.radians(south))
    )


def build_subscription(
    welcome: Mapping[str, Any], *,
    bbox: Sequence[float] | None = None,
    mmsi: Sequence[str | int] | None = None,
    subscription_id: str = "darkfleet-positions",
) -> dict[str, Any]:
    """Use the provider's welcome limits; never assume worldwide access."""
    limits = welcome.get("limits")
    if not isinstance(limits, Mapping):
        raise ValueError("welcome frame omitted subscription limits")
    payload: dict[str, Any] = {
        "type": "subscribe", "id": subscription_id,
        "msg_types": POSITION_MESSAGE_TYPES, "fields": "full",
    }
    if bbox is not None and mmsi:
        raise ValueError("choose bbox or MMSI watchlist; combining filters is an AND")
    if bbox is not None:
        cap = limits.get("bbox_area_km2_per_account")
        if cap is None:
            raise ValueError("provider did not report its bounding-box area limit")
        area = validate_bbox_km2(bbox)
        if float(cap) > 0 and area > float(cap):
            raise ValueError(f"requested area {area:.0f} km² exceeds provider limit {float(cap):.0f} km²")
        west, south, east, north = map(float, bbox)
        payload["bbox"] = [{"west": west, "south": south, "east": east, "north": north}]
    elif mmsi:
        clean = sorted({int(str(x).strip()) for x in mmsi})
        if any(not (100000000 <= x <= 999999999) for x in clean):
            raise ValueError("watchlist entries must be nine-digit MMSIs")
        cap = limits.get("mmsi_per_account")
        if cap is None:
            raise ValueError("provider did not report its account MMSI limit")
        if int(cap) > 0 and len(clean) > int(cap):
            raise ValueError(f"watchlist has {len(clean)} MMSIs; provider limit is {cap}")
        payload["mmsi"] = clean
    else:
        cap = limits.get("bbox_area_km2_per_account")
        if cap is None:
            raise ValueError("provider did not report whether worldwide access is allowed")
        if float(cap) != 0:
            raise ValueError("worldwide access is not enabled; provide --bbox or --mmsi")
    return payload


def source_directory(welcome: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    sources = welcome.get("sources")
    if not isinstance(sources, list):
        raise ValueError("welcome frame omitted its licence directory")
    result = {}
    for item in sources:
        if isinstance(item, Mapping) and item.get("id") is not None:
            key = str(item["id"])
            result[key] = {
                "id": key,
                "license": str(item.get("license") or ""),
                "source": str(item.get("source") or ""),
                "attribution": str(item.get("attribution") or ""),
            }
    return result


def frame_to_observation(
    frame: Mapping[str, Any], *,
    sources: Mapping[str, Mapping[str, str]],
    received_at: str | None = None,
) -> dict[str, Any] | None:
    """Normalize a position frame and retain its source-specific licence metadata."""
    if frame.get("type") != "position" or not isinstance(frame.get("data"), Mapping):
        return None
    data = frame["data"]
    mmsi = str(data.get("mmsi") or "").strip()
    if not (mmsi.isdigit() and len(mmsi) == 9 and mmsi != "000000000"):
        return None
    lat, lon = _num(data.get("lat")), _num(data.get("lon"))
    if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    rx_ts = data.get("rx_ts")
    if not isinstance(rx_ts, str):
        return None
    try:
        event_time = datetime.fromisoformat(rx_ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if event_time.tzinfo is None or event_time.utcoffset() is None:
        return None
    license_id = str(frame.get("license") or "")
    license_info = sources.get(license_id)
    if not license_info or license_id == "0":
        return None
    dedupe = data.get("dedupe_key") or f"{mmsi}:{rx_ts}"
    return {
        "mmsi": mmsi,
        "timestamp": event_time.isoformat(),
        "received_at": data.get("ingest_ts") or received_at or datetime.now(timezone.utc).isoformat(),
        "latitude": lat, "longitude": lon,
        "sog": _num(data.get("sog")), "cog": _num(data.get("cog")),
        "heading": _num(data.get("heading")),
        "imo": data.get("imo"), "vessel_name": data.get("shipname"),
        "navigation_status": data.get("nav_status"),
        "message_type": data.get("msg_type"),
        "source_id": f"pelyr:{license_id}", "source_url": SOURCE_URL,
        "source_record_id": f"pelyr:{license_id}:{dedupe}",
        "provider_source": license_info["source"] or "Pelyr aggregated stream",
        "provider_license_id": license_id,
        "provider_license": license_info["license"],
        "provider_attribution": license_info["attribution"],
        "provider_frame_id": frame.get("id"),
        "provider_dedupe_key": data.get("dedupe_key"),
        "callsign": data.get("callsign"), "ship_type": data.get("shiptype"),
        "destination": data.get("destination"), "draught": _num(data.get("draught")),
        "eta": data.get("eta"), "length_m": _num(data.get("length")),
        "beam_m": _num(data.get("beam")),
        "observation_origin": "provider_aggregated_stream",
        "direct_reception": None, "synthesized": None,
        "redistribution_status": (
            "restricted_do_not_redistribute" if license_id == "1"
            else "source_specific_terms_review_required"
        ),
    }


async def collect(
    *, api_key: str, output_path: Path, duration_seconds: int = 60,
    max_events: int = 10000, bbox: Sequence[float] | None = None,
    mmsi: Sequence[str | int] | None = None,
) -> dict[str, Any]:
    if not api_key.strip():
        raise ValueError("PELYR_API_KEY is required")
    if not 1 <= duration_seconds <= MAX_DURATION_SECONDS:
        raise ValueError(f"duration_seconds must be 1..{MAX_DURATION_SECONDS}")
    if not 1 <= max_events <= 100000:
        raise ValueError("max_events must be 1..100000")
    try:
        from websockets.asyncio.client import connect
    except ImportError as exc:
        raise RuntimeError("Install with: pip install -e '.[ais-live]'") from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"frames": 0, "position_frames": 0, "accepted_positions": 0,
              "invalid_positions": 0, "unknown_or_unasserted_licence": 0,
              "provider_errors": 0, "dropped_frames": 0}
    errors: list[str] = []
    heartbeat: dict[str, Any] = {}
    confirmation: dict[str, Any] = {}
    started = datetime.now(timezone.utc)
    with output_path.open("w", encoding="utf-8") as handle:
        async with connect(
            STREAM_URL,
            additional_headers={"Authorization": f"Bearer {api_key.strip()}"},
            open_timeout=20, close_timeout=5, ping_interval=20, ping_timeout=20,
            max_size=1024 * 1024,
        ) as ws:
            raw_welcome = await asyncio.wait_for(ws.recv(), timeout=10)
            welcome = json.loads(raw_welcome)
            if not isinstance(welcome, dict) or welcome.get("type") != "welcome":
                raise RuntimeError("expected Pelyr welcome frame")
            sources = source_directory(welcome)
            subscription = build_subscription(welcome, bbox=bbox, mmsi=mmsi)
            await ws.send(json.dumps(subscription, separators=(",", ":")))
            deadline = asyncio.get_running_loop().time() + duration_seconds
            while asyncio.get_running_loop().time() < deadline and counts["position_frames"] < max_events:
                remaining = deadline - asyncio.get_running_loop().time()
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, remaining))
                except asyncio.TimeoutError:
                    break
                counts["frames"] += 1
                try:
                    frame = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    errors.append("non_json_frame")
                    continue
                if not isinstance(frame, dict):
                    continue
                kind = frame.get("type")
                if kind == "subscribed":
                    confirmation = frame
                    notes = frame.get("notes")
                    if isinstance(notes, list):
                        errors.extend(str(x)[:250] for x in notes)
                elif kind == "error":
                    counts["provider_errors"] += 1
                    errors.append(f"{frame.get('code', 'provider_error')}: {str(frame.get('message', ''))[:200]}")
                    if frame.get("fatal") is True:
                        raise RuntimeError(errors[-1])
                elif kind == "heartbeat":
                    heartbeat = frame
                    counts["dropped_frames"] = max(counts["dropped_frames"], int(frame.get("dropped") or 0))
                elif kind == "notice":
                    errors.append("notice:" + str(frame.get("code") or "unknown"))
                elif kind == "position":
                    counts["position_frames"] += 1
                    lic = str(frame.get("license") or "")
                    if lic not in sources or lic == "0":
                        counts["unknown_or_unasserted_licence"] += 1
                        continue
                    row = frame_to_observation(frame, sources=sources)
                    if row is None:
                        counts["invalid_positions"] += 1
                        continue
                    handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                    counts["accepted_positions"] += 1
                    if counts["accepted_positions"] % 100 == 0:
                        handle.flush()
    if not confirmation:
        errors.append("subscription_confirmation_not_received")
    if heartbeat.get("feed") == "stalled":
        errors.append("provider_upstream_feed_stalled")
    if counts["unknown_or_unasserted_licence"]:
        errors.append("frames_with_unknown_or_unasserted_licence_were_skipped")
    if counts["invalid_positions"]:
        errors.append("invalid_position_frames_were_skipped")
    finished = datetime.now(timezone.utc)
    key_info = welcome.get("key") if isinstance(welcome.get("key"), Mapping) else {}
    limits = welcome.get("limits") if isinstance(welcome.get("limits"), Mapping) else {}
    return {
        "status": "completed_with_warnings" if errors or counts["dropped_frames"] else "completed",
        "provider": "Pelyr OPEN-AIS", "source_url": SOURCE_URL,
        "started_at": started.isoformat(), "finished_at": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 2),
        "key_scope": key_info.get("scope"), "provider_limits": dict(limits),
        "sources": list(sources.values()), "subscription": subscription,
        "subscription_confirmation": confirmation, "heartbeat": heartbeat,
        "counts": counts, "errors": errors, "output_file": str(output_path),
        "coverage_notice": "The subscription limits do not establish actual geographic completeness; upstream receiver and source coverage must be measured separately.",
        "notice": (
            "Provider-aggregated AIS, not independently verified truth. Use rx_ts as "
            "observation time. Pelyr licence id 1 is non-redistributable; other source "
            "licences require separate review. Keep this output private unless written "
            "permission expressly allows public display or redistribution."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-seconds", type=int, default=60)
    parser.add_argument("--max-events", type=int, default=10000)
    parser.add_argument("--bbox", help="west,south,east,north; optional only when access allows")
    parser.add_argument("--mmsi", help="comma-separated nine-digit MMSIs")
    parser.add_argument("--output", default="data/private/pelyr_positions.jsonl")
    parser.add_argument("--status-output", default="data/private/pelyr_status.json")
    args = parser.parse_args()
    bbox = [float(x.strip()) for x in args.bbox.split(",")] if args.bbox else None
    mmsi = [x.strip() for x in args.mmsi.split(",") if x.strip()] if args.mmsi else None
    try:
        status = asyncio.run(collect(
            api_key=os.environ.get("PELYR_API_KEY", ""),
            output_path=Path(args.output), duration_seconds=args.duration_seconds,
            max_events=args.max_events, bbox=bbox, mmsi=mmsi,
        ))
    except Exception as exc:
        status = {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                  "provider": "Pelyr OPEN-AIS",
                  "retrieved_at": datetime.now(timezone.utc).isoformat()}
        Path(args.status_output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.status_output).write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(status, indent=2))
        return 1
    Path(args.status_output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.status_output).write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(status, indent=2))
    return 0 if status["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
