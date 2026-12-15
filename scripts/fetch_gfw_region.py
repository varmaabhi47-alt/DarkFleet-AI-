"""Run one bounded GFW region in an isolated process."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from darkfleet.satellite.gfw import fetch_all
from darkfleet.satellite.gfw_intelligence import fetch_extended_events, fetch_4wings_dataset, fetch_event_stats, FOURWINGS_DATASETS

def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--name",required=True)
    parser.add_argument("--bbox",required=True)
    parser.add_argument("--days",type=int,default=7)
    parser.add_argument("--page-size",type=int,default=500)
    parser.add_argument("--max-pages",type=int,default=1)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    result=fetch_all(json.loads(args.bbox),args.days,page_size=args.page_size,max_pages=args.max_pages)
    # Add event classes omitted by the initial collector.
    extended = fetch_extended_events(json.loads(args.bbox), args.days,
        page_size=1000, max_pages=10)
    result.setdefault("sources", {})["extended_events"] = extended
    result.setdefault("records", []).extend(extended.get("records", []))
    result["record_count"] = len(result["records"])
    # Keep each 4Wings product as an explicitly aggregated grid layer.
    extra_layers = {}
    for layer, (dataset, filters) in FOURWINGS_DATASETS.items():
        layer_result = fetch_4wings_dataset(json.loads(args.bbox), dataset,
            args.days, filters=filters)
        extra_layers[layer] = layer_result
        result["records"].extend(layer_result.get("records", []))
    # A second AIS-presence report uses spatial aggregation and VESSEL_ID
    # grouping to expose exact MMSI/IMO/name/flag identifiers for each vessel.
    vessel_presence = fetch_4wings_dataset(json.loads(args.bbox),
        "public-global-presence:latest", args.days, spatial_aggregation=True,
        group_by="VESSEL_ID", temporal_resolution="ENTIRE")
    extra_layers["ais_presence_vessels"] = vessel_presence
    result["records"].extend(vessel_presence.get("records", []))
    result["sources"]["fourwings_extra"] = extra_layers
    event_stats = fetch_event_stats(json.loads(args.bbox), args.days)
    result["sources"]["event_stats"] = event_stats
    result["record_count"] = len(result["records"])
    all_new_sources = [extended, event_stats] + list(extra_layers.values())
    new_states = [source.get("status") for source in all_new_sources]
    if any(state in {"error", "partial"} for state in new_states) or (
        "success" in new_states and any(state not in {"success", "success_no_candidates"} for state in new_states)
    ):
        result["status"] = "partial"
    result["region"]=args.name
    target=Path(args.output)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"region":args.name,"status":result.get("status"),"record_count":result.get("record_count")}),flush=True)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
