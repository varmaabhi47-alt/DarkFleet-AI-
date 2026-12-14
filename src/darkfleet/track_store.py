"""Persistent, provenance-preserving SQLite storage for normalized AIS observations.

This is a local store, not a live feed or a claim of verified vessel positions.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager
from urllib.parse import urlsplit
from pathlib import Path
from typing import Any, Iterable, Mapping


SCHEMA_VERSION = 1


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_observation(row: Mapping[str, Any]) -> None:
    mmsi = str(row.get("mmsi", ""))
    if len(mmsi) != 9 or not mmsi.isdigit() or mmsi == "000000000":
        raise ValueError("observation has invalid MMSI")
    try:
        timestamp = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("observation has invalid timestamp") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("observation timestamp must include a timezone")
    try:
        latitude = float(row["latitude"])
        longitude = float(row["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("observation has invalid coordinates") from exc
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("observation coordinates are out of range")
    if not str(row.get("source_id", "")).strip():
        raise ValueError("observation is missing source_id")
    source_url = row.get("source_url")
    try:
        parsed = urlsplit(source_url.strip()) if isinstance(source_url, str) else None
        _ = parsed.port if parsed is not None else None
    except ValueError as exc:
        raise ValueError("observation has malformed source_url") from exc
    if (parsed is None or parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname or any(char.isspace() for char in parsed.hostname) or parsed.username is not None
            or parsed.password is not None):
        raise ValueError("observation is missing a valid HTTP(S) source_url")


def _canonical_timestamp(value: Any) -> str:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.astimezone(timezone.utc).isoformat()


def _observation_key(row: Mapping[str, Any]) -> str:
    # Same-source position identity; normalize timezone offsets before deduplication.
    fields = [
        str(row["mmsi"]), _canonical_timestamp(row["timestamp"]), float(row["latitude"]),
        float(row["longitude"]), str(row["source_id"]),
        str(row.get("source_record_id") or ""),
    ]
    payload = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _connect(database_path: str | Path) -> sqlite3.Connection:
    path = str(database_path)
    if path == ":memory:":
        raise ValueError("Track storage requires a file-backed SQLite database")
    path = str(Path(path).expanduser())
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def _database(database_path: str | Path):
    connection = _connect(database_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_track_store(database_path: str | Path) -> None:
    """Create the versioned SQLite schema if it does not already exist."""
    with _database(database_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ais_observations (
                id INTEGER PRIMARY KEY,
                observation_key TEXT NOT NULL UNIQUE,
                mmsi TEXT NOT NULL,
                position_timestamp TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_url TEXT NOT NULL,
                source_record_id TEXT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                payload_json TEXT NOT NULL,
                first_ingested_at TEXT NOT NULL,
                last_ingested_at TEXT NOT NULL,
                seen_count INTEGER NOT NULL DEFAULT 1 CHECK (seen_count >= 1)
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ais_mmsi_time
            ON ais_observations (mmsi, position_timestamp)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS darkfleet_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        connection.execute(
            "INSERT OR IGNORE INTO darkfleet_metadata(key, value) VALUES (?, ?)",
            ("track_store_schema_version", str(SCHEMA_VERSION)),
        )


def store_ais_observations(
    database_path: str | Path,
    observations: Iterable[Mapping[str, Any]],
) -> dict[str, int]:
    """Insert new observations and count repeat deliveries without losing audit data."""
    initialize_track_store(database_path)
    inserted = duplicates = 0
    now = _utc_now()
    with _database(database_path) as connection:
        for row in observations:
            if not isinstance(row, Mapping):
                raise ValueError("each observation must be an object")
            _validate_observation(row)
            key = _observation_key(row)
            payload = json.dumps(dict(row), ensure_ascii=False, sort_keys=True)
            cursor = connection.execute("""
                INSERT INTO ais_observations (
                    observation_key, mmsi, position_timestamp, source_id,
                    source_url, source_record_id, latitude, longitude,
                    payload_json, first_ingested_at, last_ingested_at, seen_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(observation_key) DO UPDATE SET
                    last_ingested_at = excluded.last_ingested_at,
                    seen_count = ais_observations.seen_count + 1
            """, (
                key, str(row["mmsi"]), _canonical_timestamp(row["timestamp"]), str(row["source_id"]),
                str(row["source_url"]), row.get("source_record_id"),
                float(row["latitude"]), float(row["longitude"]), payload, now, now,
            ))
            if cursor.rowcount == 1:
                # SQLite reports one affected row for both insert and conflict update;
                # inspect the durable count to distinguish first-seen from repeat.
                seen = connection.execute(
                    "SELECT seen_count FROM ais_observations WHERE observation_key = ?",
                    (key,),
                ).fetchone()["seen_count"]
                if seen == 1:
                    inserted += 1
                else:
                    duplicates += 1
    return {"inserted_count": inserted, "duplicate_delivery_count": duplicates}


def query_ais_track(
    database_path: str | Path,
    mmsi: str,
    *,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    """Return a vessel's stored observations in chronological order."""
    if not (str(mmsi).isdigit() and len(str(mmsi)) == 9):
        raise ValueError("MMSI must be a nine-digit string")
    if isinstance(limit, bool) or limit <= 0:
        raise ValueError("limit must be positive")
    initialize_track_store(database_path)
    with _database(database_path) as connection:
        rows = connection.execute("""
            SELECT payload_json, seen_count, first_ingested_at, last_ingested_at
            FROM ais_observations
            WHERE mmsi = ?
            ORDER BY position_timestamp ASC, id ASC
            LIMIT ?
        """, (str(mmsi), int(limit))).fetchall()
    result = []
    for row in rows:
        item = json.loads(row["payload_json"])
        item["store_metadata"] = {
            "seen_count": row["seen_count"],
            "first_ingested_at": row["first_ingested_at"],
            "last_ingested_at": row["last_ingested_at"],
        }
        result.append(item)
    return result


def get_track_store_summary(database_path: str | Path) -> dict[str, int]:
    initialize_track_store(database_path)
    with _database(database_path) as connection:
        row = connection.execute("""
            SELECT COUNT(*) AS observation_count,
                   COUNT(DISTINCT mmsi) AS vessel_count,
                   COALESCE(SUM(seen_count - 1), 0) AS repeat_delivery_count
            FROM ais_observations
        """).fetchone()
    return {
        "observation_count": row["observation_count"],
        "vessel_count": row["vessel_count"],
        "repeat_delivery_count": row["repeat_delivery_count"],
    }
