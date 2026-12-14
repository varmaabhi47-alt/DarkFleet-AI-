"""Explainable two-tier vessel-to-sanctions identity matching."""
from __future__ import annotations
import difflib
import re
import unicodedata
from typing import Any, Iterable, Mapping

def _norm(value: Any) -> str:
    if value is None: return ""
    text=unicodedata.normalize("NFKD",str(value)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+"," ",text).split())

def _get(record: Mapping[str,Any], *paths: str) -> list[str]:
    found=[]
    for path in paths:
        value: Any=record
        for part in path.split("."):
            value=value.get(part) if isinstance(value,Mapping) else None
        if isinstance(value,list): found.extend(str(x) for x in value if x)
        elif value: found.append(str(value))
    return found

def _imo_valid(value: str) -> bool:
    digits=re.sub(r"\D","",value)
    return len(digits)==7 and sum(int(digits[i])*(7-i) for i in range(6))%10==int(digits[6])

def _name_values(record: Mapping[str,Any]) -> set[str]:
    values=set(_get(record,"name","ship_name","subject.name"))
    for path in ("aliases","subject.aliases"):
        aliases: Any=record
        for part in path.split("."):
            aliases=aliases.get(part) if isinstance(aliases,Mapping) else None
        if isinstance(aliases,list):
            for alias in aliases:
                if isinstance(alias,Mapping):
                    parts=[alias.get(key) for key in ("name","whole_name","first_name","last_name","firstName","lastName")]
                    value=" ".join(str(part) for part in parts if part)
                    if value: values.add(value)
                elif alias: values.add(str(alias))
    return {_norm(value) for value in values if _norm(value)}

def match_vessel_to_sanctions(vessel: Mapping[str,Any], sanctions: Iterable[Mapping[str,Any]],
                              *, fuzzy_threshold: float=0.88) -> list[dict[str,Any]]:
    if not 0.5 <= fuzzy_threshold <= 1:
        raise ValueError("fuzzy_threshold must be in [0.5,1]")
    matches=[]
    v_imos=[re.sub(r"\\D","",x) for x in _get(vessel,"imo","identifiers.imo","subject.identifiers.imo")
            if len(re.sub(r"\\D","",x))==7]
    v_mmsis=[re.sub(r"\\D","",x) for x in _get(vessel,"mmsi","ssvid","identifiers.mmsi","subject.identifiers.mmsi")
             if len(re.sub(r"\\D","",x))==9]
    v_names=_name_values(vessel)
    v_calls={_norm(x) for x in _get(vessel,"callsign","call_sign","callsigns") if _norm(x)}
    v_flags={_norm(x) for x in _get(vessel,"flag","flag_current_believed","flags") if _norm(x)}
    for record in sanctions:
        subject=record.get("subject") if isinstance(record.get("subject"),Mapping) else {}
        s_imos=[re.sub(r"\\D","",x) for x in _get(record,"imo","subject.imo","subject.identifiers.imo")
                if len(re.sub(r"\\D","",x))==7]
        s_mmsis=[re.sub(r"\\D","",x) for x in _get(record,"mmsi","subject.mmsi","subject.identifiers.mmsi")
                 if len(re.sub(r"\\D","",x))==9]
        s_names=_name_values(record)
        s_calls={_norm(x) for x in _get(record,"callsign","call_sign","subject.callsign","subject.call_sign")
                 if _norm(x)}
        fields=[]
        exact_imos=set(s_imos).intersection(v_imos)
        if exact_imos:
            fields.append("imo")
            if any(not _imo_valid(value) for value in exact_imos):
                fields.append("imo_checksum_invalid")
        if set(s_mmsis).intersection(v_mmsis):
            fields.append("mmsi")
        if fields:
            matches.append(_result(record,"exact",1.0,fields))
            continue
        subject_type=_norm(subject.get("authority_subject_type"))
        is_ship=(subject_type in {"ship","vessel"} or bool(s_imos or s_mmsis or
                 subject.get("vessel_type") or s_calls))
        fuzzy=[]
        if is_ship and s_names and v_names:
            score=max(difflib.SequenceMatcher(None,a,b).ratio() for a in v_names for b in s_names)
            if score>=fuzzy_threshold:
                fuzzy.append(("name_or_alias",score))
        if is_ship and s_calls and v_calls and s_calls.intersection(v_calls):
            fuzzy.append(("callsign",1.0))
        if fuzzy:
            best=max(score for _,score in fuzzy)
            matched=[field for field,score in fuzzy if score>=fuzzy_threshold]
            prior_flags={_norm(x) for x in _get(record,"previous_flags","subject.previous_flags")}
            flag_change=bool(v_flags and prior_flags and not v_flags.intersection(prior_flags))
            if flag_change:
                matched.append("flag_history_signal")
            confidence=min(0.95,0.65*best+0.1*min(len(matched)-1,2))
            matches.append(_result(record,"fuzzy",confidence,matched))
    return sorted(matches,key=lambda x:(x["match_tier"]!="exact",-x["confidence_score"]))

def _result(record: Mapping[str,Any],tier: str,score: float,fields: list[str]) -> dict[str,Any]:
    return {"match_tier":tier,"confidence_score":round(score,4),"matched_fields":sorted(set(fields)),
        "sanctions_record":dict(record),"raw_authority_fields":record.get("raw_source_record",dict(record)),"evidence_links":[record.get("source_url")] if record.get("source_url") else [],
        "human_review_required":True,
        "notice":"Research identity candidate only; verify against the issuing authority and primary records."}
