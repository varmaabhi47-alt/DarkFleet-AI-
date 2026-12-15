"""GitHub Actions daily runner. All outputs are source-backed or explicitly unavailable."""
from __future__ import annotations
import json, os, sys, io, time, subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
from darkfleet.satellite.gfw import fetch_all
from darkfleet.satellite.gfw_intelligence import collect_vessel_intelligence, link_gfw_registry_candidates, link_gfw_ais_presence_candidates, fetch_4wings_dataset
from darkfleet.satellite.gee_sar import verify_events
from darkfleet.reports.builder import build_report
from darkfleet.reports.ai_brief import generate_brief

def compact_source_diagnostics(value):
    """Keep failure logs bounded; never dump full GFW result payloads into Actions logs."""
    if not isinstance(value,dict):
        return {"detail":str(value)[:500]}
    summary={}
    for key in ("status","record_count","http_status","source","source_url"):
        if key in value:
            summary[key]=value[key]
    error=value.get("error")
    if error:
        summary["error"]=error if isinstance(error,(str,int,float,bool)) else {
            k:v for k,v in error.items() if k in {"message","reason","http_status","status"}
        } if isinstance(error,dict) else str(error)[:500]
    pages=value.get("pages")
    if isinstance(pages,list):
        summary["pages"]=[{k:p.get(k) for k in
            ("event_type","type","page","offset","returned","total","next_offset",
             "truncated","status","http_status","reason")}
            for p in pages if isinstance(p,dict)]
    for key,child in value.items():
        if key in {"records","entries","data","raw_entry","metadata","rate_limit"}:
            continue
        if isinstance(child,dict) and key not in summary:
            summary[key]=compact_source_diagnostics(child)
    return summary


def summarize_gfw_source(value, *, keep_stats=False):
    """Retain provenance and compact diagnostics, not raw grid/event rows."""
    if not isinstance(value,dict):
        return {}
    out={}
    for key in ("status","source","dataset","api_version","record_count",
                "retrieved_at","source_url","query","pagination","rate_limit","error"):
        if key in value:
            out[key]=value[key]
    if isinstance(value.get("pages"),list):
        out["pages"]=[{k:p.get(k) for k in
            ("event_type","type","page","offset","returned","total","next_offset",
             "truncated","status","http_status","reason")}
            for p in value["pages"] if isinstance(p,dict)]
    if keep_stats and isinstance(value.get("data"),dict):
        data=value["data"]
        out["data"]={k:data[k] for k in ("numEvents","numVessels","numFlags","flags","timeseries","groups") if k in data}
    return out


def summarize_gfw_regions(regions):
    result={}
    for region, sources in regions.items():
        if not isinstance(sources,dict):
            continue
        summary={}
        for key,value in sources.items():
            if key=="fourwings_extra" and isinstance(value,dict):
                summary[key]={name:summarize_gfw_source(item) for name,item in value.items()}
            else:
                summary[key]=summarize_gfw_source(value,keep_stats=(key=="event_stats"))
        result[region]=summary
    return result


DASHBOARD_GFW_EVENT_TYPES = {
    "encounter", "loitering", "ais_gap", "apparent_fishing",
    "port_visit", "longline_set", "dark_rendezvous",
}


def select_dashboard_gfw_records(records, event_limit=2000, sar_limit=500):
    """Select a bounded dashboard sample while screening uses every vessel event."""
    events=[row for row in records if row.get("record_type") in DASHBOARD_GFW_EVENT_TYPES]
    sar=[row for row in records if row.get("record_type")=="sar_unmatched_grid_cell"]
    priorities={"ais_gap":0,"dark_rendezvous":1,"encounter":2,"loitering":3,
                "apparent_fishing":4,"port_visit":5,"longline_set":6}
    def event_time(row):
        value=row.get("end") or row.get("start") or ""
        try:
            return datetime.fromisoformat(str(value).replace("Z","+00:00")).timestamp()
        except (TypeError,ValueError,OverflowError):
            return 0.0
    def detections(row):
        try:
            return float(row.get("detections",0) or 0)
        except (TypeError,ValueError):
            return 0.0
    events.sort(key=lambda row:(priorities.get(row.get("record_type"),99),-event_time(row)))
    sar.sort(key=detections,reverse=True)
    selected=events[:max(0,int(event_limit))] + sar[:max(0,int(sar_limit))]
    return selected, len(events), len(sar)


def compact_sanctions_match(match):
    """Retain decision-useful sanctions evidence without duplicating full source records."""
    record=match.get("sanctions_record") if isinstance(match.get("sanctions_record"),dict) else {}
    raw=match.get("raw_authority_fields") if isinstance(match.get("raw_authority_fields"),dict) else {}
    aliases=raw.get("aliases") if isinstance(raw.get("aliases"),list) else []
    identifiers=raw.get("identifiers") if isinstance(raw.get("identifiers"),list) else []
    vessel_info=raw.get("vessel_info") if isinstance(raw.get("vessel_info"),dict) else {}
    match["sanctions_record"]={k:record[k] for k in
        ("record_type","source_id","jurisdiction","source_url","retrieved_at","subject","designation")
        if k in record}
    match["raw_authority_fields"]={
        k:raw[k] for k in ("uid","first_name","last_name","sdn_type","programs") if k in raw}
    if aliases:
        match["raw_authority_fields"]["aliases"]=[
            {k:item[k] for k in ("first_name","last_name","name","type","category") if k in item}
            for item in aliases[:5] if isinstance(item,dict)]
    if identifiers:
        match["raw_authority_fields"]["identifiers"]=[
            {k:item[k] for k in ("type","number") if k in item}
            for item in identifiers[:8] if isinstance(item,dict)]
    if vessel_info:
        match["raw_authority_fields"]["vessel_info"]={
            k:vessel_info[k] for k in
            ("callSign","vesselType","vesselFlag","tonnage","grossRegisteredTonnage") if k in vessel_info}
    return {k:match[k] for k in
        ("match_tier","confidence_score","matched_fields","sanctions_record",
         "raw_authority_fields","evidence_links","human_review_required","notice") if k in match}


def compact_report_for_dashboard(report, dashboard_records, unresolved_limit=2000,
                                 related_limit=10, flagged_limit=5000,
                                 sanctions_match_limit=5):
    """Keep screening counts complete while bounding nested dashboard evidence."""
    report["events"]=dashboard_records
    unresolved=report.get("unresolved_events",[])
    report["unresolved_events_total"]=len(unresolved)
    unresolved.sort(key=lambda row:str(row.get("end") or row.get("start") or ""),reverse=True)
    report["unresolved_events"]=unresolved[:max(0,int(unresolved_limit))]
    related_total=related_shown=0
    flagged=report.get("flagged_vessels",[])
    report["flagged_vessels_total"]=len(flagged)
    flagged.sort(key=lambda v:(v.get("triage_score",0),v.get("confidence_score") or 0),reverse=True)
    for vessel in flagged:
        related=vessel.get("related_events",[])
        related_total+=len(related)
        related.sort(key=lambda row:str(row.get("event_start") or ""),reverse=True)
        vessel["related_events_total"]=len(related)
        vessel["related_events"]=related[:max(0,int(related_limit))]
        related_shown+=len(vessel["related_events"])
        matches=vessel.get("sanctions_matches",[])
        vessel["sanctions_matches_total"]=len(matches)
        vessel["sanctions_matches"]=[
            compact_sanctions_match(match) for match in matches[:max(0,int(sanctions_match_limit))]
            if isinstance(match,dict)]
    report["flagged_vessels"]=flagged[:max(0,int(flagged_limit))]
    report["flagged_vessels_shown"]=len(report["flagged_vessels"])
    report["dashboard_limits"]={
        "event_records_shown":len(dashboard_records),
        "unresolved_events_shown":len(report["unresolved_events"]),
        "unresolved_events_total":report["unresolved_events_total"],
        "flagged_vessels_shown":report["flagged_vessels_shown"],
        "flagged_vessels_total":report["flagged_vessels_total"],
        "related_events_per_vessel_limit":int(related_limit),
        "related_event_evidence_total":related_total,
        "related_event_evidence_shown":related_shown,
        "sanctions_matches_per_vessel_limit":int(sanctions_match_limit),
        "notice":"All candidates are screened. Dashboard case arrays are bounded; full screening results and source evidence are preserved in the GFW research artifact."
    }
    return report




def stage(message: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {message}", flush=True)

def write_json(path:Path,data:dict)->None:
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def main()->int:
    started=datetime.now(timezone.utc).isoformat()
    status={"started_at":started,"sources":{},"errors":[]}
    data=ROOT/"data/processed";site=ROOT/"site/data"
    data.mkdir(parents=True,exist_ok=True);site.mkdir(parents=True,exist_ok=True)
    sanctions=[
        ("uk","ingest-uk-csv",data/"uk_sanctions_list.jsonl"),
        ("ofac","ingest-ofac-xml",data/"ofac_sdn.jsonl"),
        ("un","ingest-un-xml",data/"un_sc_consolidated.jsonl"),
        ("eu","ingest-eu-xml",data/"eu_financial_sanctions.jsonl"),
    ]
    sanction_paths=[]
    print("STAGE sanctions: starting four independent official feeds", flush=True)
    stage("Starting four independent sanctions-feed ingestions")
    def ingest_sanction(item):
        name,command,path=item
        started_at=time.monotonic()
        try:
            result=subprocess.run(
                [sys.executable,"-c",
                 "from darkfleet.sanctions.feeds import main; raise SystemExit(main())",
                 command,"--output",str(path)],
                cwd=ROOT,capture_output=True,text=True,timeout=60,check=False)
            detail=(result.stderr or result.stdout or "")[-2000:]
            ok=result.returncode==0 and path.exists() and path.stat().st_size>0
            return name,path,("success" if ok else "error"),detail,round(time.monotonic()-started_at,2)
        except subprocess.TimeoutExpired as exc:
            detail=((exc.stderr or exc.stdout or "") if isinstance(exc.stderr,str) else "Sanctions source exceeded its 60-second limit.")[-2000:]
            return name,path,"error",detail,round(time.monotonic()-started_at,2)
        except Exception as exc:
            return name,path,"error",f"{type(exc).__name__}: {exc}",round(time.monotonic()-started_at,2)
    # These four official sanctions feeds are independent. Fetch them concurrently;
    # keep GFW requests sequential below to respect its API quota and rate limits.
    with ThreadPoolExecutor(max_workers=4) as pool:
        sanction_results=list(pool.map(ingest_sanction,sanctions))
    stage("Sanctions-feed workers returned; recording per-source outcomes")
    for name,path,state,detail,latency in sanction_results:
        status["sources"][name]={"status":state,"completed_at":datetime.now(timezone.utc).isoformat(),
                                 "output":str(path.relative_to(ROOT)),"detail":detail,
                                 "latency_seconds":latency}
        if state=="success": sanction_paths.append(path)
        else: status["errors"].append({"source":name,"reason":detail or "Ingestion failed or produced no data."})
    stage("Starting bounded GFW regional collection")
    print("STAGE sanctions: finished all feed workers", flush=True)
    config=json.loads((ROOT/"config/maritime_regions.json").read_text(encoding="utf-8"))
    print("STAGE GFW: starting bounded regional collection", flush=True)
    gfw_started=time.monotonic()
    gfw_results=[];gfw_sources={};gfw_states=[]
    def fetch_region(region):
        label=region["name"]
        output=data/("gfw_region_"+str(config.get("regions",[]).index(region))+".json")
        command=[sys.executable,str(ROOT/"scripts/fetch_gfw_region.py"),
            "--name",label,"--bbox",json.dumps(region["bbox"]),
            "--days",str(int(os.getenv("GFW_DAYS","7"))),
            "--page-size",str(int(os.getenv("GFW_EVENTS_PAGE_SIZE","500"))),
            "--max-pages",str(int(os.getenv("GFW_EVENTS_MAX_PAGES","5"))),
            "--output",str(output)]
        started_at=time.monotonic()
        try:
            result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,
                timeout=180,check=False)
            if result.returncode != 0:
                detail=(result.stderr or result.stdout or "GFW region process failed")[-2000:]
                return label,None,detail,round(time.monotonic()-started_at,2)
            if not output.exists() or output.stat().st_size == 0:
                return label,None,"GFW region process returned no output file",round(time.monotonic()-started_at,2)
            return label,json.loads(output.read_text(encoding="utf-8")),None,round(time.monotonic()-started_at,2)
        except subprocess.TimeoutExpired:
            return label,None,"GFW region exceeded its hard 180-second process deadline",round(time.monotonic()-started_at,2)
        except Exception as exc:
            return label,None,f"{type(exc).__name__}: {exc}",round(time.monotonic()-started_at,2)
    # GFW 4Wings permits only one active report per token. Each region process
    # includes SAR and multiple 4Wings reports, so region workers must be serialized
    # to avoid provider-side concurrent-report 429 responses. The 180-second
    # per-region deadline still bounds each isolated process.
    with ThreadPoolExecutor(max_workers=1) as pool:
        region_results=list(pool.map(fetch_region,config.get("regions",[])))
    for label,result,error,region_latency in region_results:
        if error:
            gfw_states.append("error")
            gfw_sources[label]={"error":error}
            status["errors"].append({"source":f"gfw:{label}","detail":error})
            continue
        for row in result.get("records",[]):
            row["query_region"]=label
            gfw_results.append(row)
        gfw_sources[label]=result.get("sources",{})
        gfw_states.append(result.get("status","error"))
        if result.get("status") not in {"success","skipped_missing_credentials"}:
            status["errors"].append({"source":f"gfw:{label}","detail":compact_source_diagnostics(result.get("sources",{}))})
    # 4Wings permits one report per token at a time. Fetch per-vessel presence
    # sequentially, separate from the parallel regional event collectors.
    vessel_presence_started=time.monotonic()
    for region in config.get("regions",[]):
        label=region["name"]
        try:
            presence=fetch_4wings_dataset(region["bbox"],"public-global-presence:latest",
                int(os.getenv("GFW_DAYS","7")),spatial_aggregation=True,
                group_by="VESSEL_ID",temporal_resolution="ENTIRE")
        except Exception as exc:
            presence={"status":"error","source":"GFW 4Wings vessel presence",
                "records":[],"record_count":0,
                "error":{"message":f"{type(exc).__name__}: {exc}"}}
        presence["region"]=label
        gfw_sources.setdefault(label,{}).setdefault("fourwings_extra",{})["ais_presence_vessels"]=presence
        for row in presence.get("records",[]):
            row["query_region"]=label
            gfw_results.append(row)
        gfw_states.append(presence.get("status","error"))
        if presence.get("status") not in {"success","skipped_missing_credentials"}:
            status["errors"].append({"source":f"gfw_ais_presence:{label}",
                "detail":compact_source_diagnostics(presence)})
    status["sources"]["gfw_ais_presence_vessels"]={
        "status":"success" if all(s.get("fourwings_extra",{}).get("ais_presence_vessels",{}).get("status")=="success" for s in gfw_sources.values()) else
                 "partial" if any(s.get("fourwings_extra",{}).get("ais_presence_vessels",{}).get("status")=="success" for s in gfw_sources.values()) else
                 "error",
        "record_count":sum(s.get("fourwings_extra",{}).get("ais_presence_vessels",{}).get("record_count",0) for s in gfw_sources.values()),
        "completed_at":datetime.now(timezone.utc).isoformat(),
        "latency_seconds":round(time.monotonic()-vessel_presence_started,2)}
    gfw_priority={"ais_gap":0,"loitering":1,"encounter":2,"sar_unmatched_grid_cell":3}
    gfw_results.sort(key=lambda row:(gfw_priority.get(row.get("record_type"),9),
        -float(row.get("detections",0) or 0)))
    gfw_state=("success" if gfw_states and all(x=="success" for x in gfw_states) else
               "skipped_missing_credentials" if gfw_states and all(x=="skipped_missing_credentials" for x in gfw_states) else
               "partial" if "success" in gfw_states else "error")
    gfw={"status":gfw_state,"records":gfw_results,"sources":gfw_sources,
         "retrieved_at":datetime.now(timezone.utc).isoformat()}
    write_json(data/"gfw_status.json",gfw)
    with (data/"gfw_events.jsonl").open("w",encoding="utf-8") as handle:
        for row in gfw_results: handle.write(json.dumps(row,ensure_ascii=False)+"\n")
    gfw_rate_limits={region:{
        "sar":sources.get("sar",{}).get("rate_limit",{}),
        "events":sources.get("events",{}).get("rate_limit",{})}
        for region,sources in gfw_sources.items()}
    status["sources"]["gfw"]={"status":gfw_state,"record_count":len(gfw_results),
        "completed_at":gfw["retrieved_at"],"latency_seconds":round(time.monotonic()-gfw_started,2),
        "rate_limit":gfw_rate_limits}
    if gfw_state != "success":
        status["errors"].append({"source":"gfw","detail":"Primary GFW feed is not fully available: "+gfw_state})
    # Resolve event-linked vessel identities against GFW registry records and
    # collect provider-produced vessel insights. This is deliberately bounded.
    identity_started=time.monotonic()
    if os.getenv("GFW_API_TOKEN"):
        try:
            gfw_vessel_intel=collect_vessel_intelligence(
                gfw_results, max_vessels=max(1,min(int(os.getenv("GFW_MAX_VESSEL_LOOKUPS","20")),50)))
        except Exception as exc:
            gfw_vessel_intel={"status":"error","searches":[],"vessel_records":[],
                "insights":{"status":"error","records":[]},
                "errors":[{"error":f"{type(exc).__name__}: {exc}"}]}
    else:
        gfw_vessel_intel={"status":"skipped_missing_credentials","searches":[],
            "vessel_records":[],"insights":{"status":"skipped_missing_credentials","records":[]},
            "error":{"reason":"GFW_API_TOKEN is not configured"}}
    gfw_ais_presence_records=[row for row in gfw_results if row.get("record_type")=="gfw_ais_presence_vessel"]
    write_json(data/"gfw_ais_presence_vessels.json",gfw_ais_presence_records)
    write_json(data/"gfw_vessel_intelligence.json",gfw_vessel_intel)
    write_json(site/"gfw_vessel_intelligence.json",gfw_vessel_intel)
    status["sources"]["gfw_vessel_intelligence"]={
        "status":gfw_vessel_intel.get("status","error"),
        "candidate_search_count":gfw_vessel_intel.get("candidate_search_count",0),
        "unique_gfw_vessel_ids":gfw_vessel_intel.get("unique_gfw_vessel_ids",0),
        "registry_records":len(gfw_vessel_intel.get("vessel_records",[])),
        "insight_records":gfw_vessel_intel.get("insights",{}).get("record_count",0),
        "completed_at":datetime.now(timezone.utc).isoformat(),
        "latency_seconds":round(time.monotonic()-identity_started,2),
        "errors":gfw_vessel_intel.get("errors",[])}
    if gfw_vessel_intel.get("status") not in {"success","success_no_candidates","skipped_missing_credentials"}:
        status["errors"].append({"source":"gfw_vessel_intelligence",
            "detail":gfw_vessel_intel.get("errors") or gfw_vessel_intel.get("error")})
    stage(f"GFW collection finished with status={gfw_state}, records={len(gfw_results)}")
    print("STAGE GFW: regional collection finished", flush=True)
    gee_started=time.monotonic()
    if os.getenv("DARKFLEET_ENABLE_GEE","false").lower() not in {"1","true","yes"}:
        gee={"status":"skipped_disabled","checked_at":datetime.now(timezone.utc).isoformat(),
             "error":"GEE execution is disabled by default in the scheduled pipeline; set DARKFLEET_ENABLE_GEE=true only after validating bounded Earth Engine execution.",
             "verifications":[]}
        write_json(data/"gee_verifications.json",gee)
        stage("GEE skipped: explicit opt-in is required")
    else:
        print("STAGE GEE: starting optional verification", flush=True)
        gee=verify_events(data/"gfw_events.jsonl",max_chips=int(os.getenv("GEE_MAX_CHIPS","10")),
            output=data/"gee_verifications.json",chip_dir=ROOT/"site/data/sar_chips")
    status["sources"]["gee"]={"status":gee.get("status"),"chip_count":len(gee.get("verifications",[])),
        "completed_at":gee.get("retrieved_at") or gee.get("checked_at"),"error":gee.get("error"),
        "latency_seconds":round(time.monotonic()-gee_started,2)}
    if gee.get("status") in {"error","partial"}: status["errors"].append({"source":"gee","detail":gee.get("error") or gee.get("errors")})
    stage(f"GEE verification finished with status={gee.get('status')}")
    stage("Building evidence report")
    print("STAGE GEE: verification finished", flush=True)
    # Screen every eligible event; only the dashboard representation is sampled.
    event_types=DASHBOARD_GFW_EVENT_TYPES
    screening_records=[row for row in gfw_results if row.get("record_type") in event_types]
    dashboard_records,event_record_count,sar_unmatched_grid_count=select_dashboard_gfw_records(
        gfw_results,event_limit=2000,sar_limit=500)
    gfw_report={"status":gfw_state,"records":screening_records,
        "sources":summarize_gfw_regions(gfw_sources),
        "retrieved_at":gfw.get("retrieved_at"),"record_count":len(gfw_results)}
    report=build_report(gfw=gfw_report,gee=gee,sanctions_files=sanction_paths,
        output=ROOT/"site/data/latest_report.json",source_status={k:v["status"] for k,v in status["sources"].items()})
    # Link all screened candidates before compacting nested evidence for the dashboard.
    link_gfw_registry_candidates(report, gfw_vessel_intel)
    link_gfw_ais_presence_candidates(report, gfw_ais_presence_records)
    # Archive full screening candidates before compacting their dashboard representation.
    write_json(data/"full_screening_results.json",{
        "schema_version":"1.0","generated_at":datetime.now(timezone.utc).isoformat(),
        "screening_summary":report.get("screening_summary",{}),
        "flagged_vessels":report.get("flagged_vessels",[]),
        "unresolved_events":report.get("unresolved_events",[]),
        "gfw_registry_link_summary":report.get("gfw_registry_link_summary",{}),
        "gfw_ais_presence_link_summary":report.get("gfw_ais_presence_link_summary",{}),
        "notice":"Full evidence for all screened candidates. Dashboard output is a bounded representation."
    })
    compact_report_for_dashboard(report,dashboard_records,unresolved_limit=2000,
        related_limit=10,flagged_limit=5000,sanctions_match_limit=5)
    source_counts=report.get("pipeline_status",{}).get("source_counts",{})
    source_counts["gfw_records"]=len(gfw_results)
    source_counts["gfw_event_records_screened"]=event_record_count
    source_counts["gfw_aggregated_grid_records_archived"]=max(0,len(gfw_results)-event_record_count)
    gfw_region_summary=summarize_gfw_regions(gfw_sources)
    report["gfw_vessel_intelligence_summary"]={
        "status":gfw_vessel_intel.get("status","unknown"),
        "candidate_search_count":gfw_vessel_intel.get("candidate_search_count",0),
        "unique_gfw_vessel_ids":gfw_vessel_intel.get("unique_gfw_vessel_ids",0),
        "registry_records":len(gfw_vessel_intel.get("vessel_records",[])),
        "insight_records":gfw_vessel_intel.get("insights",{}).get("record_count",0)}
    report["gfw_collection"]={"status":gfw_state,"record_count":len(gfw_results),
        "dashboard_record_count":len(dashboard_records),
        "event_records_received":event_record_count,
        "event_records_in_dashboard":min(2000,event_record_count),
        "unresolved_events_total":report.get("unresolved_events_total",0),
        "unresolved_events_in_dashboard":len(report.get("unresolved_events",[])),
        "flagged_vessels_total":report.get("flagged_vessels_total",0),
        "flagged_vessels_shown":report.get("flagged_vessels_shown",0),
        "sar_unmatched_grid_count":sar_unmatched_grid_count,
        "sar_grid_rows_in_dashboard":min(500,sar_unmatched_grid_count),
        "aggregated_4wings_grid_count":sum(
            layer.get("record_count",0) for sources in gfw_sources.values()
            for layer_name,layer in (sources.get("fourwings_extra",{}).items() if isinstance(sources.get("fourwings_extra"),dict) else [])
            if layer_name!="ais_presence_vessels"),
        "ais_presence_vessel_records":len(gfw_ais_presence_records),
        "ais_presence_link_summary":report.get("gfw_ais_presence_link_summary",{}),
        "retrieved_at":gfw.get("retrieved_at"),"regions":gfw_region_summary,
        "notice":"Full raw regional GFW payloads are archived as a workflow artifact. All eligible vessel events are screened. The dashboard displays at most 2,000 prioritized vessel events and 500 highest-detection SAR grid cells. Full SAR, Sentinel-2, AIS-presence and fishing-effort grid rows are archived in the workflow artifact; aggregate cell centres are not individual vessel positions. Vessel-level AIS presence rows are region aggregates, not continuous tracks."}
    write_json(site/"gfw_activity_summary.json",report["gfw_collection"])
    write_json(data/"gfw_activity_summary.json",report["gfw_collection"])
    stage("Evidence report built; starting bounded AI brief enrichment")
    brief_started=time.monotonic()
    print("STAGE AI briefs: starting bounded enrichment", flush=True)
    briefs=[];brief_errors=[]
    max_briefs=max(0,min(int(os.getenv("LLM_MAX_BRIEFS","10")),50))
    top_vessels=sorted(report.get("flagged_vessels",[]),
        key=lambda vessel:(vessel.get("triage_score",0),vessel.get("confidence_score") or 0),reverse=True)[:max_briefs]
    # Bound the wall-clock time of optional LLM enrichment. Serial 45-second
    # network timeouts across ten vessels could otherwise hold publication for
    # several minutes. Preserve input order and keep deterministic fallbacks.
    workers=max(1,min(int(os.getenv("LLM_BRIEF_WORKERS","5")),5,len(top_vessels) or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        brief_results=list(pool.map(generate_brief,top_vessels))
    for vessel,brief in zip(top_vessels,brief_results):
        vessel["compliance_brief"]=brief["brief"]
        vessel["brief_status"]=brief["status"]
        briefs.append({"vessel_key":vessel.get("imo") or vessel.get("mmsi") or vessel.get("name"),**brief})
        if brief["status"] in {"fallback_upstream_error","fallback_missing_endpoint"}:
            brief_errors.append({"vessel_key":vessel.get("imo") or vessel.get("mmsi") or vessel.get("name"),
                                 "error":brief.get("error","LLM endpoint unavailable")})
    ai_status="partial" if brief_errors else "success" if briefs else "no_eligible_vessels"
    write_json(site/"ai_briefs.json",{"status":ai_status,"briefs":briefs,"errors":brief_errors,
        "notice":"AI summaries are constrained to structured evidence and are not legal determinations."})
    status["sources"]["ai_briefs"]={"status":ai_status,"brief_count":len(briefs),
        "provider":"configured LLM or deterministic evidence template","errors":brief_errors,
        "completed_at":datetime.now(timezone.utc).isoformat(),
        "latency_seconds":round(time.monotonic()-brief_started,2)}
    if brief_errors: status["errors"].append({"source":"ai_briefs","detail":brief_errors})
    stage(f"AI brief enrichment finished with status={ai_status}, briefs={len(briefs)}")
    print("STAGE AI briefs: enrichment finished", flush=True)
    status["completed_at"]=datetime.now(timezone.utc).isoformat()
    status["overall"]="partial" if status["errors"] or any(v["status"] in {"error","partial"} for v in status["sources"].values()) else "success"
    report["pipeline_status"]={"overall":status["overall"],"sources":status["sources"],
        "errors":status["errors"],"started_at":status["started_at"],"completed_at":status["completed_at"]}
    write_json(ROOT/"site/data/latest_report.json",report)
    write_json(ROOT/"site/data/pipeline_status.json",status)
    print(json.dumps(status,indent=2), flush=True)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
