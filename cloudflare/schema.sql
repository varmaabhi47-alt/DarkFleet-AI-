CREATE TABLE IF NOT EXISTS vessels (
  mmsi TEXT PRIMARY KEY,
  name TEXT,
  ship_type INTEGER,
  imo INTEGER,
  callsign TEXT,
  destination TEXT,
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  sog_kt REAL,
  cog REAL,
  last_seen TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vessels_last_seen ON vessels(last_seen);
CREATE TABLE IF NOT EXISTS collection_status (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  generated_at TEXT NOT NULL,
  started_at TEXT,
  status TEXT NOT NULL,
  frames_received INTEGER NOT NULL DEFAULT 0,
  vessel_count INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  duration_seconds INTEGER NOT NULL DEFAULT 0,
  provider_role TEXT,
  provider_limits TEXT
);