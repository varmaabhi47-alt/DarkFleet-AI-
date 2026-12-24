from __future__ import annotations
from datetime import datetime, timezone, timedelta
from .config import ANCHOR_MIN_MINUTES, ANCHOR_SOG_KT, STALE_AFTER_MINUTES
from .db import connect
from .geofence import is_inside, classify_exit

def iso(dt: datetime) -> str:
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def category(code):
    if code is None: return "unknown"
    if 80 <= code <= 89: return "tanker"
    if 70 <= code <= 79: return "cargo"
    if 60 <= code <= 69: return "passenger"
    if 30 <= code <= 39: return "fishing"
    return "other"

def upsert_vessel_meta(mmsi: int, name=None, ship_type=None, imo=None, callsign=None, destination=None):
    stamp=iso(datetime.now(timezone.utc))
    with connect() as c:
        c.execute("""INSERT INTO vessels(mmsi,name,imo,vessel_type,vessel_type_str,callsign,destination,updated_at)
          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(mmsi) DO UPDATE SET
          name=COALESCE(excluded.name,vessels.name),imo=COALESCE(excluded.imo,vessels.imo),
          vessel_type=COALESCE(excluded.vessel_type,vessels.vessel_type),
          vessel_type_str=COALESCE(excluded.vessel_type_str,vessels.vessel_type_str),
          callsign=COALESCE(excluded.callsign,vessels.callsign),
          destination=COALESCE(excluded.destination,vessels.destination),updated_at=excluded.updated_at""",
          (mmsi,name,imo,ship_type,category(ship_type),callsign,destination,stamp))

def process_position(mmsi: int, lat: float, lon: float, sog: float|None=None,
                     cog: float|None=None, timestamp: datetime|None=None,
                     name: str|None=None, ship_type: int|None=None,
                     imo: int|None=None, destination: str|None=None,
                     region: str="hormuz") -> list[str]:
    timestamp=timestamp or datetime.now(timezone.utc)
    stamp=iso(timestamp)
    inside=is_inside(lat,lon,region)
    events=[]
    with connect() as c:
        c.execute("BEGIN")
        c.execute("""INSERT INTO vessels(mmsi,name,imo,vessel_type,vessel_type_str,destination,updated_at)
          VALUES(?,?,?,?,?,?,?) ON CONFLICT(mmsi) DO UPDATE SET
          name=COALESCE(excluded.name,vessels.name), imo=COALESCE(excluded.imo,vessels.imo),
          vessel_type=COALESCE(excluded.vessel_type,vessels.vessel_type),
          vessel_type_str=COALESCE(excluded.vessel_type_str,vessels.vessel_type_str),
          destination=COALESCE(excluded.destination,vessels.destination),updated_at=excluded.updated_at""",
          (mmsi,name,imo,ship_type,category(ship_type),destination,stamp))
        old=c.execute("SELECT * FROM vessel_state WHERE mmsi=? AND region=?",(mmsi,region)).fetchone()
        prev_inside=bool(old["inside"]) if old else False
        prev_anchor=bool(old["anchored"]) if old else False
        stopped=datetime.fromisoformat(old["stopped_since"].replace("Z","+00:00")) if old and old["stopped_since"] else None
        if inside and sog is not None and sog < ANCHOR_SOG_KT:
            stopped=stopped or timestamp
        else:
            stopped=None
        anchored=bool(inside and stopped and timestamp-stopped >= timedelta(minutes=ANCHOR_MIN_MINUTES))
        if inside and not prev_inside: events.append("entered")
        if prev_inside and not inside: events.append("exited")
        if anchored and not prev_anchor: events.append("anchored")
        if prev_anchor and not anchored and inside: events.append("resumed")
        for event in events:
            direction=classify_exit(lat,lon,region) if event=="exited" else None
            c.execute("INSERT INTO transitions(mmsi,region,event_type,direction,lat,lon,sog_kt,at) VALUES(?,?,?,?,?,?,?,?)",
                      (mmsi,region,event,direction,lat,lon,sog,stamp))
        c.execute("""INSERT INTO vessel_state(mmsi,region,lat,lon,sog_kt,cog,inside,anchored,stopped_since,last_seen,stale)
          VALUES(?,?,?,?,?,?,?,?,?,?,0) ON CONFLICT(mmsi) DO UPDATE SET
          region=excluded.region,lat=excluded.lat,lon=excluded.lon,sog_kt=excluded.sog_kt,cog=excluded.cog,
          inside=excluded.inside,anchored=excluded.anchored,stopped_since=excluded.stopped_since,
          last_seen=excluded.last_seen,stale=0""",
          (mmsi,region,lat,lon,sog,cog,int(inside),int(anchored),iso(stopped) if stopped else None,stamp))
    return events

def mark_stale(region: str="hormuz", now: datetime|None=None) -> int:
    now=now or datetime.now(timezone.utc)
    cutoff=iso(now-timedelta(minutes=STALE_AFTER_MINUTES))
    with connect() as c:
        cur=c.execute("UPDATE vessel_state SET stale=1 WHERE region=? AND last_seen < ? AND stale=0",(region,cutoff))
        return cur.rowcount
