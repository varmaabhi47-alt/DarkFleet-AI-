from __future__ import annotations
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from .db import connect
from .config import API_HOST, API_PORT, REGION
from .regions import REGIONS

def snapshot(region=REGION):
    with connect() as c:
        state=c.execute("""SELECT COUNT(*) total,
          SUM(CASE WHEN inside=1 AND stale=0 THEN 1 ELSE 0 END) inside_now,
          SUM(CASE WHEN anchored=1 AND stale=0 THEN 1 ELSE 0 END) anchored_now,
          SUM(CASE WHEN stale=1 THEN 1 ELSE 0 END) stale
          FROM vessel_state WHERE region=?""",(region,)).fetchone()
        types=c.execute("""SELECT COALESCE(v.vessel_type_str,'unknown') type,COUNT(*) count
          FROM vessel_state s LEFT JOIN vessels v USING(mmsi)
          WHERE s.region=? AND s.inside=1 AND s.stale=0 GROUP BY type""",(region,)).fetchall()
        transitions=c.execute("""SELECT t.*,v.name,v.vessel_type_str FROM transitions t
          LEFT JOIN vessels v USING(mmsi) WHERE t.region=? ORDER BY t.id DESC LIMIT 50""",(region,)).fetchall()
        return {"region":region,"region_label":REGIONS[region]["label"],
          "counts":dict(state),"by_type":[dict(x) for x in types],
          "recent_transitions":[dict(x) for x in transitions]}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/","/state","/health"):
            self.send_error(404); return
        try:
            data={"service":"TankTrack","status":"ok"} if self.path=="/health" else snapshot()
            body=json.dumps(data,default=str).encode()
            self.send_response(200); self.send_header("Content-Type","application/json")
            self.send_header("Access-Control-Allow-Origin","*")
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        except Exception as exc:
            body=json.dumps({"status":"error","message":str(exc)}).encode()
            self.send_response(500); self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self,fmt,*args): pass

def serve():
    print(f"TankTrack API at http://{API_HOST}:{API_PORT}")
    HTTPServer((API_HOST,API_PORT),Handler).serve_forever()
