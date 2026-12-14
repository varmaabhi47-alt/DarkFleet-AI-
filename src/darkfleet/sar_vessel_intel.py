"""Conservative association of SAR bright-target candidates with AIS reports."""
from __future__ import annotations
from datetime import datetime, timezone
import json, math
from pathlib import Path


def _timestamp(value):
    if not isinstance(value,str) or not value.strip(): return None
    try: dt=datetime.fromisoformat(value.strip().replace("Z","+00:00"))
    except ValueError: return None
    if dt.tzinfo is None or dt.utcoffset() is None: return None
    return dt.astimezone(timezone.utc)


def _distance_m(lon1,lat1,lon2,lat2):
    radius=6371008.8
    p1,p2=math.radians(lat1),math.radians(lat2)
    dp=math.radians(lat2-lat1); dl=math.radians(lon2-lon1)
    a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*radius*math.asin(min(1.0,math.sqrt(a)))


def associate_cfar_candidates_with_ais(predictions_path,ais_jsonl_path,output_path,*,scene_acquired_at,
                                         max_distance_m=1000.0,time_tolerance_minutes=15.0):
    acquired=_timestamp(scene_acquired_at)
    if acquired is None: raise ValueError("scene_acquired_at must be a timezone-aware ISO-8601 timestamp")
    for name,value,minimum in (("max_distance_m",max_distance_m,0.0),("time_tolerance_minutes",time_tolerance_minutes,0.0)):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=minimum:
            raise ValueError(f"{name} must be finite and greater than {minimum}")
    predictions_path=Path(predictions_path); ais_path=Path(ais_jsonl_path); output=Path(output_path)
    if output.exists(): raise FileExistsError(f"Refusing to overwrite existing report: {output}")
    try: doc=json.loads(predictions_path.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc: raise ValueError(f"Cannot read CFAR GeoJSON: {exc}") from exc
    if not isinstance(doc,dict) or doc.get("type")!="FeatureCollection" or not isinstance(doc.get("features"),list):
        raise ValueError("Predictions must be a GeoJSON FeatureCollection")
    meta=doc.get("darkfleet_metadata")
    supported_detectors = ("CA-CFAR", "DarkFleet-OSSDD-FasterRCNN")
    if not isinstance(meta,dict) or meta.get("detector") not in supported_detectors:
        raise ValueError("Input must contain DarkFleet CA-CFAR or georeferenced OSSDD detector metadata")
    ais=[]; rejected=0
    with ais_path.open("r",encoding="utf-8") as handle:
        for line_number,line in enumerate(handle,1):
            if not line.strip(): continue
            try: item=json.loads(line)
            except json.JSONDecodeError as exc: raise ValueError(f"Invalid AIS JSON on line {line_number}") from exc
            if not isinstance(item,dict): rejected+=1; continue
            ts=_timestamp(item.get("timestamp"))
            mmsi=str(item.get("mmsi","")).strip()
            try: lat=float(item.get("latitude")); lon=float(item.get("longitude"))
            except (TypeError,ValueError): rejected+=1; continue
            if ts is None or len(mmsi)!=9 or not mmsi.isdigit() or mmsi=="000000000" or not (-90<=lat<=90 and -180<=lon<=180):
                rejected+=1; continue
            ais.append({"mmsi":mmsi,"timestamp":ts,"latitude":lat,"longitude":lon,
                        "source_id":item.get("source_id"),"source_url":item.get("source_url"),
                        "source_record_id":item.get("source_record_id")})
    tolerance_seconds=float(time_tolerance_minutes)*60
    time_filtered=[x for x in ais if abs((x["timestamp"]-acquired).total_seconds())<=tolerance_seconds]
    associations=[]
    for feature in doc["features"]:
        if not isinstance(feature,dict) or not isinstance(feature.get("geometry"),dict): raise ValueError("Malformed candidate feature")
        geometry=feature["geometry"]
        if geometry.get("type")!="Point" or not isinstance(geometry.get("coordinates"),list) or len(geometry["coordinates"])<2:
            raise ValueError("Every CFAR candidate must have a WGS84 Point geometry")
        try: lon,lat=float(geometry["coordinates"][0]),float(geometry["coordinates"][1])
        except (TypeError,ValueError) as exc: raise ValueError("Invalid candidate coordinates") from exc
        if not (-180<=lon<=180 and -90<=lat<=90): raise ValueError("Candidate coordinate outside WGS84 bounds")
        nearby=[]
        for report in time_filtered:
            distance=_distance_m(lon,lat,report["longitude"],report["latitude"])
            if distance<=max_distance_m:
                nearby.append({"mmsi":report["mmsi"],"distance_m":round(distance,2),
                    "ais_timestamp":report["timestamp"].isoformat(),"source_id":report["source_id"],
                    "source_url":report["source_url"],"source_record_id":report["source_record_id"]})
        nearby.sort(key=lambda x:x["distance_m"])
        props=feature.get("properties") or {}
        associations.append({"candidate_id":props.get("candidate_id"),
            "candidate_coordinate_wgs84":[lon,lat],"ais_association_status":"nearby_ais_report_found" if nearby else "no_nearby_ais_report_in_supplied_data",
            "nearby_ais_reports":nearby,"human_review_required":True,
            "not_a_vessel_identification":True,"not_proof_of_ais_manipulation":True})
    result={"status":"association_complete","scene_id":meta.get("scene_id"),
        "scene_acquired_at":acquired.isoformat(),"scene_acquisition_time_source":"user_supplied_cli_argument",
        "candidate_count":len(associations),"valid_ais_records":len(ais),
        "ais_records_within_time_window":len(time_filtered),"rejected_ais_records":rejected,
        "max_distance_m":float(max_distance_m),"time_tolerance_minutes":float(time_tolerance_minutes),
        "associations":associations,
        "interpretation":"A nearby AIS report is only a spatial/temporal correspondence candidate. No nearby report means only that none was found in the supplied AIS data and time window; it does not establish a dark vessel, AIS shutdown, spoofing, or wrongdoing. AIS coverage, sampling, scene timing and geolocation uncertainty can explain mismatches.",
        "provenance":{"candidate_file":str(predictions_path.resolve()),"ais_file":str(ais_path.resolve())}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x",encoding="utf-8") as handle: json.dump(result,handle,ensure_ascii=False,indent=2,allow_nan=False); handle.write("\n")
    return result
