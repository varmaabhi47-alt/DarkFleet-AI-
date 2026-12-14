"""Create an honest report when the bounded daily pipeline cannot finish."""
from __future__ import annotations
import json, os
from datetime import datetime, timezone
from pathlib import Path
from darkfleet.reports.builder import build_report

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data/processed"
SITE=ROOT/"site/data"

def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default

def main():
    reason=os.getenv("DARKFLEET_PIPELINE_ABORT_REASON","Daily evidence pipeline did not complete within its time budget.")
    gfw=read_json(DATA/"gfw_status.json",{"status":"not_completed","records":[],"sources":{},"error":reason})
    gee=read_json(DATA/"gee_verifications.json",{"status":"not_completed","verifications":[],"error":reason})
    sanctions=[]
    for name in ("uk_sanctions_list.jsonl","ofac_sdn.jsonl","un_sc_consolidated.jsonl","eu_financial_sanctions.jsonl"):
        path=DATA/name
        if path.exists() and path.stat().st_size:
            sanctions.append(path)
    sources={name:{"status":"not_completed_or_partial","detail":reason}
             for name in ("uk","ofac","un","eu","gfw","gee","ai_briefs")}
    sources["gfw"]={"status":gfw.get("status","not_completed")}
    sources["gee"]={"status":gee.get("status","not_completed")}
    report=build_report(gfw=gfw,gee=gee,sanctions_files=sanctions,
                        output=SITE/"latest_report.json",source_status={k:v["status"] for k,v in sources.items()})
    finished=datetime.now(timezone.utc).isoformat()
    pipeline={"started_at":None,"completed_at":finished,"overall":"partial",
              "errors":[{"source":"pipeline","detail":reason}],
              "sources":sources,
              "notice":"This is a degraded, partial report. Missing sources were not treated as successful."}
    report["pipeline_status"]={"overall":"partial","sources":{k:v["status"] for k,v in sources.items()},
        "errors":pipeline["errors"],"notice":pipeline["notice"]}
    (SITE/"latest_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (SITE/"pipeline_status.json").write_text(json.dumps(pipeline,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if not (SITE/"ai_briefs.json").exists():
        (SITE/"ai_briefs.json").write_text(json.dumps({"status":"not_completed","briefs":[],
            "errors":[{"source":"ai_briefs","detail":reason}]},indent=2)+"\n",encoding="utf-8")
    print(json.dumps(pipeline,indent=2))

if __name__=="__main__":
    main()
