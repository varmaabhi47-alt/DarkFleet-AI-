from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("TANKTRACK_DB_PATH", ROOT / "tanktrack.db"))
OPENWATERS_API_KEY = os.getenv("OPENWATERS_API_KEY", "")
REGION = os.getenv("TANKTRACK_REGION", "hormuz").lower()
ANCHOR_SOG_KT = float(os.getenv("ANCHOR_SOG_KT", "0.5"))
ANCHOR_MIN_MINUTES = int(os.getenv("ANCHOR_MIN_MINUTES", "15"))
STALE_AFTER_MINUTES = int(os.getenv("STALE_AFTER_MINUTES", "90"))
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8088"))
