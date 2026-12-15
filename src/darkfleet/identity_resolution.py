"""Explainable two-tier vessel-to-sanctions identity matching."""
from __future__ import annotations
import difflib
import re
import unicodedata
from typing import Any, Iterable, Mapping

from rapidfuzz import fuzz, process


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


class SanctionsMatcher:
    """Pre-index sanctions identities once; use fast fuzzy retrieval before exact scoring."""

    def __init__(self, sanctions: Iterable[Mapping[str,Any]]):
        self.records=list(sanctions)
        self.metadata=[]
        self.imo_index: dict[str,set[int]]={}
        self.mmsi_index: dict[str,set[int]]={}
        self.callsign_index: dict[str,set[int]]={}
        self.name_choices=[]
        for index,record in enumerate(self.records):
            subject=record.get("subject") if isinstance(record.get("subject"),Mapping) else {}
            imos={re.sub(r"\D","",x) for x in _get(record,"imo","subject.imo","subject.identifiers.imo")
                  if len(re.sub(r"\D","",x))==7}
            mmsis={re.sub(r"\D","",x) for x in _get(record,"mmsi","subject.mmsi","subject.identifiers.mmsi")
                   if len(re.sub(r"\D","",x))==9}
            names=_name_values(record)
            calls={_norm(x) for x in _get(record,"callsign","call_sign","subject.callsign","subject.call_sign") if _norm(x)}
            is_ship=(_norm(subject.get("authority_subject_type")) in {"ship","vessel"} or
                     bool(imos or mmsis or subject.get("vessel_type") or calls))
            self.metadata.append((imos,mmsis,names,calls,is_ship))
            for value in imos: self.imo_index.setdefault(value,set()).add(index)
            for value in mmsis: self.mmsi_index.setdefault(value,set()).add(index)
            for value in calls: self.callsign_index.setdefault(value,set()).add(index)
            if is_ship:
                for name in names: self.name_choices.append((name,index))
        self.name_values=[item[0] for item in self.name_choices]

    def match(self, vessel: Mapping[str,Any], *, fuzzy_threshold: float=0.88) -> list[dict[str,Any]]:
        if not 0.5 <= fuzzy_threshold <= 1:
            raise ValueError("fuzzy_threshold must be in [0.5,1]")
        v_imos={re.sub(r"\D","",x) for x in _get(vessel,"imo","identifiers.imo","subject.identifiers.imo")
                if len(re.sub(r"\D","",x))==7}
        v_mmsis={re.sub(r"\D","",x) for x in _get(vessel,"mmsi","ssvid","identifiers.mmsi","subject.identifiers.mmsi")
                 if len(re.sub(r"\D","",x))==9}
        v_names=_name_values(vessel)
        v_calls={_norm(x) for x in _get(vessel,"callsign","call_sign","callsigns") if _norm(x)}
        v_flags={_norm(x) for x in _get(vessel,"flag","flag_current_believed","flags") if _norm(x)}

        exact_ids=set()
        for value in v_imos: exact_ids.update(self.imo_index.get(value,()))
        for value in v_mmsis: exact_ids.update(self.mmsi_index.get(value,()))
        candidate_ids=set(exact_ids)
        for value in v_calls: candidate_ids.update(self.callsign_index.get(value,()))

        # RapidFuzz only retrieves a deliberately broad candidate set. The final
        # acceptance threshold and confidence remain the existing difflib score.
        for name in v_names:
            if self.name_values:
                for _choice,_score,choice_index in process.extract(
                    name,self.name_values,scorer=fuzz.ratio,score_cutoff=70,limit=None
                ):
                    candidate_ids.add(self.name_choices[choice_index][1])

        matches=[]
        for index in candidate_ids:
            record=self.records[index]
            s_imos,s_mmsis,s_names,s_calls,is_ship=self.metadata[index]
            fields=[]
            exact_imos=s_imos.intersection(v_imos)
            if exact_imos:
                fields.append("imo")
                if any(not _imo_valid(value) for value in exact_imos):
                    fields.append("imo_checksum_invalid")
            if s_mmsis.intersection(v_mmsis): fields.append("mmsi")
            if fields:
                matches.append(_result(record,"exact",1.0,fields))
                continue
            fuzzy=[]
            if is_ship and s_names and v_names:
                score=max(difflib.SequenceMatcher(None,a,b).ratio() for a in v_names for b in s_names)
                if score>=fuzzy_threshold: fuzzy.append(("name_or_alias",score))
            if is_ship and s_calls and v_calls and s_calls.intersection(v_calls):
                fuzzy.append(("callsign",1.0))
            if fuzzy:
                best=max(score for _,score in fuzzy)
                matched=[field for field,score in fuzzy if score>=fuzzy_threshold]
                prior_flags={_norm(x) for x in _get(record,"previous_flags","subject.previous_flags")}
                flag_change=bool(v_flags and prior_flags and not v_flags.intersection(prior_flags))
                if flag_change: matched.append("flag_history_signal")
                confidence=min(0.95,0.65*best+0.1*min(len(matched)-1,2))
                matches.append(_result(record,"fuzzy",confidence,matched))
        return sorted(matches,key=lambda x:(x["match_tier"]!="exact",-x["confidence_score"]))


def match_vessel_to_sanctions(vessel: Mapping[str,Any], sanctions: Iterable[Mapping[str,Any]],
                              *, fuzzy_threshold: float=0.88) -> list[dict[str,Any]]:
    """Compatibility wrapper for callers that match one vessel at a time."""
    return SanctionsMatcher(sanctions).match(vessel,fuzzy_threshold=fuzzy_threshold)


def _result(record: Mapping[str,Any],tier: str,score: float,fields: list[str]) -> dict[str,Any]:
    return {"match_tier":tier,"confidence_score":round(score,4),"matched_fields":sorted(set(fields)),
        "sanctions_record":dict(record),"raw_authority_fields":record.get("raw_source_record",dict(record)),"evidence_links":[record.get("source_url")] if record.get("source_url") else [],
        "human_review_required":True,
        "notice":"Research identity candidate only; verify against the issuing authority and primary records."}
