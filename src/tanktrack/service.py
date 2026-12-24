from __future__ import annotations
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from .db import connect
from .config import API_HOST, API_PORT, REGION
from .regions import REGIONS

def snapshot(region=REGION):
    with connect() as c:
        state=c.execute("""SELECT COUNT(*) total,
          COALESCE(SUM(CASE WHEN inside=1 AND stale=0 THEN 1 ELSE 0 END),0) inside_now,
          COALESCE(SUM(CASE WHEN anchored=1 AND stale=0 THEN 1 ELSE 0 END),0) anchored_now,
          COALESCE(SUM(CASE WHEN stale=1 THEN 1 ELSE 0 END),0) stale
          FROM vessel_state WHERE region=?""",(region,)).fetchone()
        types=c.execute("""SELECT COALESCE(v.vessel_type_str,'unknown') type,COUNT(*) count
          FROM vessel_state s LEFT JOIN vessels v USING(mmsi)
          WHERE s.region=? AND s.inside=1 AND s.stale=0 GROUP BY type""",(region,)).fetchall()
        transitions=c.execute("""SELECT t.*,v.name,v.vessel_type_str FROM transitions t
          LEFT JOIN vessels v USING(mmsi) WHERE t.region=? ORDER BY t.id DESC LIMIT 50""",(region,)).fetchall()
        return {"region":region,"region_label":REGIONS[region]["label"],
          "counts":dict(state),"by_type":[dict(x) for x in types],
          "recent_transitions":[dict(x) for x in transitions]}

DASHBOARD="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TankTrack</title>
<style>
:root{color-scheme:dark;font-family:Inter,system-ui,sans-serif;background:#0b1220;color:#e7edf7}
body{margin:0;padding:28px;max-width:1100px;margin:auto}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{margin:0;font-size:28px}small,.muted{color:#91a0b8}.pill{border:1px solid #33445f;border-radius:30px;padding:7px 12px;font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin:28px 0}
.card,section{background:#121d30;border:1px solid #263650;border-radius:14px;padding:18px}.value{font-size:34px;font-weight:700;margin-top:10px}
h2{font-size:17px;margin:0 0 14px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:10px;border-bottom:1px solid #263650}th{color:#91a0b8}
#notice{margin:16px 0;color:#91a0b8}a{color:#8fc5ff}
</style></head><body><header><div><h1>TankTrack</h1><div class="muted">Vessel geofence and tanker activity monitor</div></div><span class="pill" id="status">CONNECTING</span></header>
<div id="notice">Waiting for the local TankTrack API…</div><div class="cards">
<div class="card"><div class="muted">Vessels observed</div><div class="value" id="total">—</div></div>
<div class="card"><div class="muted">Inside region now</div><div class="value" id="inside">—</div></div>
<div class="card"><div class="muted">Anchored now</div><div class="value" id="anchored">—</div></div>
<div class="card"><div class="muted">Stale observations</div><div class="value" id="stale">—</div></div></div>
<section><h2 id="region">Recent transitions</h2><table><thead><tr><th>UTC time</th><th>Vessel</th><th>Type</th><th>Event</th><th>Speed</th></tr></thead><tbody id="events"><tr><td colspan="5">No feed data yet.</td></tr></tbody></table></section>
<p class="muted">AIS reception is incomplete by nature. A missing or stale signal is not proof of wrongdoing. <a href="/state">Raw JSON state</a></p>
<script>
async function refresh(){try{const r=await fetch('/state',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();const c=d.counts;
document.getElementById('status').textContent='API ONLINE';document.getElementById('notice').textContent='Region: '+d.region_label+' · Refreshes every 30 seconds';
document.getElementById('region').textContent=d.region_label+' · Recent transitions';
for(const k of ['total','inside_now','anchored_now','stale'])document.getElementById(({total:'total',inside_now:'inside',anchored_now:'anchored',stale:'stale'})[k]).textContent=c[k]??0;
const body=document.getElementById('events');body.innerHTML='';
if(!d.recent_transitions.length){body.innerHTML='<tr><td colspan="5">No events recorded yet. Start the AIS stream to populate live data.</td></tr>'}
for(const e of d.recent_transitions){const tr=document.createElement('tr');for(const v of [(e.at||'').replace('T',' ').replace('Z',''),e.name||String(e.mmsi),e.vessel_type_str||'unknown',e.event_type,e.sog_kt==null?'—':Number(e.sog_kt).toFixed(1)+' kt']){const td=document.createElement('td');td.textContent=v;tr.appendChild(td)}body.appendChild(tr)}
}catch(e){document.getElementById('status').textContent='API OFFLINE';document.getElementById('notice').textContent='No API response. Start tanktrack serve and the AIS stream.'}}
refresh();setInterval(refresh,30000);
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/":
            body=DASHBOARD.encode()
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body);return
        if self.path not in ("/state","/health"):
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
    print(f"TankTrack dashboard at http://{API_HOST}:{API_PORT}")
    HTTPServer((API_HOST,API_PORT),Handler).serve_forever()
