from __future__ import annotations
import sqlite3
from .config import DB_PATH

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS vessels(
 mmsi INTEGER PRIMARY KEY, name TEXT, imo INTEGER, vessel_type INTEGER,
 vessel_type_str TEXT, callsign TEXT, destination TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vessel_state(
 mmsi INTEGER PRIMARY KEY REFERENCES vessels(mmsi), region TEXT NOT NULL,
 lat REAL NOT NULL, lon REAL NOT NULL, sog_kt REAL, cog REAL,
 inside INTEGER NOT NULL, anchored INTEGER NOT NULL DEFAULT 0,
 stopped_since TEXT, last_seen TEXT NOT NULL, stale INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS transitions(
 id INTEGER PRIMARY KEY AUTOINCREMENT, mmsi INTEGER NOT NULL,
 region TEXT NOT NULL, event_type TEXT NOT NULL, direction TEXT,
 lat REAL, lon REAL, sog_kt REAL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transitions_at ON transitions(at);
CREATE INDEX IF NOT EXISTS idx_state_region ON vessel_state(region,inside);
"""

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    return c

def healthcheck():
    with connect() as c:
        return c.execute("SELECT 1").fetchone()[0] == 1
