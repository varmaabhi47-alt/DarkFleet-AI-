"""Deterministic static-site report assembly from source-backed JSON evidence."""
from __future__ import annotations
import json
from datetime import datetime,timezone
from pathlib import Path
from typing import Any

DISCLAIMER=("All risk flags, identity matches, event records and SAR bright-target indications are explainable "
"research indicators for human review, not legal determinations or proof of sanctions evasion. "
"Absence of an AIS match is not proof that AIS was disabled.")

def build_report(*,gfw:dict[str,Any]|None=None,gee:dict[str,Any]|None=None,
                 sanctions_files:list[str|Path]|None=None,output:str|Path="site/data/latest_report.json") -> dict[str,Any]:
    statuses={"gfw":gfw.get("status","not_run") if gfw else "not_run",
              "gee":gee.get("status","not_run") if gee else "not_run"}
    errors=[]
    if gfw and gfw.get("error"): errors.append({"source":"gfw","detail":gfw["error"]})
    if gee and gee.get("error"): errors.append({"source":"gee","detail":gee["error"]})
    records=(gfw or {}).get("records",[])
    flagged=[]
    for item in records:
        if item.get("record_type")=="sar_unmatched_grid_cell" or item.get("record_type") in {"encounter","loitering"}:
            flagged.append({"name":item.get("shipName") or item.get("vessel",{}).get("name"),
                "imo":item.get("imo") or item.get("vessel",{}).get("imo"),
                "mmsi":item.get("mmsi") or item.get("vessel",{}).get("ssvid"),
                "flag":item.get("flag") or item.get("vessel",{}).get("flag"),
                "event_type":item.get("record_type"),"latitude":item.get("lat") or item.get("position",{}).get("lat"),
                "longitude":item.get("lon") or item.get("position",{}).get("lon"),
                "source_url":item.get("source_url") or (gfw or {}).get("sources",{}).get("sar",{}).get("source_url"),
                "retrieved_at":item.get("retrieved_at"),"raw_authority_fields":item})
    verifications=(gee or {}).get("verifications",[])
    report={"schema_version":"1.0","generated_at":datetime.now(timezone.utc).isoformat(),
        "pipeline_status":{"overall":"success" if all(v in {"success","not_run"} for v in statuses.values()) and not errors else "partial",
            "sources":statuses,"errors":errors,"source_counts":{"gfw_records":len(records),"gee_chips":len(verifications)}},
        "events":records,"flagged_vessels":flagged,"sar_verifications":verifications,
        "disclaimer":DISCLAIMER,
        "research_use":"GFW and Google Earth Engine integrations are intended for eligible non-commercial research use; users must review current provider terms and quotas."}
    target=Path(output);target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report
