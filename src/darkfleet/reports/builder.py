"""Deterministic static-site report assembly from source-backed JSON evidence."""
from __future__ import annotations
import json, time
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
from darkfleet.identity_resolution import SanctionsMatcher
from darkfleet.risk_scoring import score_vessel

DISCLAIMER=("All risk flags, identity matches, event records and SAR bright-target indications are explainable "
"research indicators for human review, not legal determinations or proof of sanctions evasion. "
"An AIS-gap event is not proof of intentional disabling; gaps can have multiple causes. Absence of an AIS match is not proof that AIS was disabled.")

def _read_jsonl(path: str|Path) -> list[dict[str,Any]]:
    rows=[]
    for number,line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(),1):
        if line.strip():
            try: rows.append(json.loads(line))
            except json.JSONDecodeError as exc: raise ValueError(f"Invalid JSONL at {path}:{number}: {exc}") from exc
    return rows

def build_report(*,gfw:dict[str,Any]|None=None,gee:dict[str,Any]|None=None,
                 sanctions_files:list[str|Path]|None=None,output:str|Path="site/data/latest_report.json",
                 source_status:dict[str,Any]|None=None) -> dict[str,Any]:
    statuses={"gfw":gfw.get("status","not_run") if gfw else "not_run",
              "gee":gee.get("status","not_run") if gee else "not_run"}
    if source_status: statuses.update(source_status)
    errors=[]
    for name, source in (("gfw",gfw),("gee",gee)):
        if source and source.get("error"): errors.append({"source":name,"detail":source["error"]})
        if source and source.get("errors"):
            errors.extend({"source":name,"detail":item} for item in source["errors"])
        if source and source.get("sources"):
            for subname, sub in source["sources"].items():
                if sub.get("error"): errors.append({"source":f"{name}.{subname}","detail":sub["error"]})
                if sub.get("status") not in {"success","skipped_missing_credentials"}:
                    statuses[f"{name}.{subname}"]=sub.get("status")
    build_started=time.monotonic()
    records=(gfw or {}).get("records",[])
    print(f"REPORT: received {len(records)} GFW records",flush=True)
    sanctions=[]
    for path in sanctions_files or []:
        read_started=time.monotonic()
        loaded=_read_jsonl(path)
        sanctions.extend(loaded)
        print(f"REPORT: loaded {len(loaded)} sanctions rows from {path} in {time.monotonic()-read_started:.1f}s (total={len(sanctions)})",flush=True)
    print(f"REPORT: building sanctions identity index for {len(sanctions)} rows",flush=True)
    matcher=SanctionsMatcher(sanctions) if sanctions else None
    print(f"REPORT: sanctions identity index ready in {time.monotonic()-build_started:.1f}s",flush=True)
    flagged=[]
    seen=set()
    eligible=0
    for item in records:
        if item.get("record_type") not in {"encounter","loitering","ais_gap"}: continue
        eligible+=1
        if eligible==1 or eligible%25==0:
            print(f"REPORT: identity review {eligible} eligible events; elapsed={time.monotonic()-build_started:.1f}s",flush=True)
        vessel=item.get("vessel") if isinstance(item.get("vessel"),dict) else {}
        identity={"name":vessel.get("name") or item.get("shipName"),
                  "imo":vessel.get("imo") or item.get("imo"),
                  "mmsi":vessel.get("ssvid") or item.get("mmsi"),
                  "callsign":vessel.get("callsign") or item.get("callsign"),
                  "flag":vessel.get("flag") or item.get("flag")}
        key=identity["imo"] or identity["mmsi"] or identity["name"]
        key=str(key or item.get("id") or len(flagged))
        if key in seen: continue
        seen.add(key)
        matches=matcher.match(identity) if matcher else []
        triage=score_vessel(item.get("record_type",""),matches)
        flagged.append({**identity,**triage,"event_type":item.get("record_type"),"event_id":item.get("id"),
            "event_start":item.get("start"),"event_end":item.get("end"),
            "latitude":(item.get("position") or {}).get("lat"),
            "longitude":(item.get("position") or {}).get("lon"),
            "source_url":item.get("source_url"),"retrieved_at":item.get("retrieved_at"),
            "sanctions_matches":matches,
            "evidence_links":sorted(set([item.get("source_url")] + [
                link for match in matches for link in match.get("evidence_links",[])
                if isinstance(link,str)]) - {None}),
            "risk_flags":["potential_sanctions_identity_match"] if matches else ["GFW_event_for_human_review"],
            "confidence_score":max([m["confidence_score"] for m in matches],default=None),
            "match_tier":matches[0]["match_tier"] if matches else None,
            "human_review_required":True})
    print(f"REPORT: identity review finished; flagged={len(flagged)} elapsed={time.monotonic()-build_started:.1f}s",flush=True)
    verifications=(gee or {}).get("verifications",[])
    report={"schema_version":"1.0","generated_at":datetime.now(timezone.utc).isoformat(),
        "pipeline_status":{"overall":"partial" if errors or any(v not in {"success","success_no_candidates","not_run","skipped_missing_credentials"} for v in statuses.values()) else "success",
            "sources":statuses,"errors":errors,"source_counts":{"gfw_records":len(records),"gee_chips":len(verifications),
            "sanctions_records":len(sanctions)}},
        "events":records,"flagged_vessels":flagged,"sar_verifications":verifications,
        "disclaimer":DISCLAIMER,
        "research_use":"GFW and Google Earth Engine integrations are intended for eligible non-commercial research use; users must review current provider terms and quotas."}
    target=Path(output);target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report
