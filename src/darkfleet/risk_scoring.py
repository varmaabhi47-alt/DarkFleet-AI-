"""Transparent, non-probabilistic research triage scoring."""
from __future__ import annotations
from typing import Any

NOTICE=("Research priority score only; not a probability, legal determination, sanctions finding, "
        "or proof of vessel identity/evasion.")

def score_vessel(event_type: str, matches: list[dict[str,Any]]) -> dict[str,Any]:
    components=[]
    if matches:
        best=sorted(matches,key=lambda x:(x.get("match_tier")!="exact",-float(x.get("confidence_score",0))))[0]
        if best.get("match_tier")=="exact":
            components.append({"signal":"exact_imo_or_mmsi_authority_match","points":75})
        elif best.get("match_tier")=="fuzzy":
            confidence=max(0.0,min(1.0,float(best.get("confidence_score",0))))
            components.append({"signal":"fuzzy_vessel_identity_candidate","points":round(50*confidence)})
        if "flag_history_signal" in best.get("matched_fields",[]):
            components.append({"signal":"documented_flag_history_difference","points":10})
    if event_type=="encounter":
        components.append({"signal":"GFW_ship_encounter_event","points":10})
    elif event_type=="loitering":
        components.append({"signal":"GFW_loitering_event","points":15})
    elif event_type=="ais_gap":
        components.append({"signal":"GFW_AIS_gap_event","points":20})
    elif event_type=="dark_rendezvous":
        components.append({"signal":"GFW_dark_rendezvous_event","points":15})
    score=min(100,sum(item["points"] for item in components))
    return {"triage_score":score,"triage_components":components,"triage_score_notice":NOTICE}
