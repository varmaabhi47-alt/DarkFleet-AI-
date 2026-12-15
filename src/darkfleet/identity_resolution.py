"""Explainable, vessel-only sanctions identity matching.

Only records explicitly identified as ships/vessels (or carrying vessel-specific
fields without a conflicting person/entity type) enter the vessel index.
Invalid IMO check digits are review candidates, never exact identity matches.
"""
from __future__ import annotations
import difflib
import re
import unicodedata
from typing import Any, Iterable, Mapping

from rapidfuzz import fuzz, process


def _norm(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _get(record: Mapping[str, Any], *paths: str) -> list[str]:
    found = []
    for path in paths:
        value: Any = record
        for part in path.split("."):
            value = value.get(part) if isinstance(value, Mapping) else None
        if isinstance(value, list):
            found.extend(str(x) for x in value if x)
        elif value:
            found.append(str(value))
    return found


def _imo_valid(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    return len(digits) == 7 and sum(int(digits[i]) * (7-i) for i in range(6)) % 10 == int(digits[6])


def _is_vessel_record(record: Mapping[str, Any]) -> bool:
    subject = record.get("subject") if isinstance(record.get("subject"), Mapping) else {}
    if subject.get("is_vessel_designation") is True:
        return True
    if subject.get("is_vessel_designation") is False:
        return False
    subject_type = _norm(subject.get("authority_subject_type"))
    if subject_type in {"ship", "vessel"}:
        return True
    if subject_type in {"individual", "person", "entity", "group", "organisation", "organization"}:
        return False
    # Only use these fallback fields when the authority did not identify a
    # conflicting person/entity subject type.
    return bool(_get(record, "imo", "subject.imo", "mmsi", "subject.mmsi",
                     "callsign", "call_sign", "subject.call_sign",
                     "vessel_type", "subject.vessel_type"))


def _name_values(record: Mapping[str, Any]) -> set[str]:
    values = set(_get(record, "name", "ship_name", "subject.name"))
    for path in ("aliases", "subject.aliases"):
        aliases: Any = record
        for part in path.split("."):
            aliases = aliases.get(part) if isinstance(aliases, Mapping) else None
        if isinstance(aliases, list):
            for alias in aliases:
                if isinstance(alias, Mapping):
                    parts = [alias.get(key) for key in
                             ("name", "whole_name", "first_name", "last_name", "firstName", "lastName")]
                    value = " ".join(str(part) for part in parts if part)
                    if value:
                        values.add(value)
                elif alias:
                    values.add(str(alias))
    return {_norm(value) for value in values if _norm(value)}


class SanctionsMatcher:
    """Pre-index vessel designations once; return evidence-tiered candidates."""

    def __init__(self, sanctions: Iterable[Mapping[str, Any]]):
        self.records = list(sanctions)
        self.metadata = []
        self.imo_index: dict[str, set[int]] = {}
        self.mmsi_index: dict[str, set[int]] = {}
        self.callsign_index: dict[str, set[int]] = {}
        self.name_choices = []
        self.excluded_non_vessel_records = 0
        for index, record in enumerate(self.records):
            if not isinstance(record, Mapping) or not _is_vessel_record(record):
                self.excluded_non_vessel_records += 1
                self.metadata.append((set(), set(), set(), set(), False))
                continue
            subject = record.get("subject") if isinstance(record.get("subject"), Mapping) else {}
            imos = {re.sub(r"\D", "", x) for x in
                    _get(record, "imo", "subject.imo", "subject.identifiers.imo")
                    if len(re.sub(r"\D", "", x)) == 7}
            mmsis = {re.sub(r"\D", "", x) for x in
                     _get(record, "mmsi", "subject.mmsi", "subject.identifiers.mmsi")
                     if len(re.sub(r"\D", "", x)) == 9}
            names = _name_values(record)
            calls = {_norm(x) for x in
                     _get(record, "callsign", "call_sign", "subject.callsign", "subject.call_sign")
                     if _norm(x)}
            self.metadata.append((imos, mmsis, names, calls, True))
            for value in imos:
                self.imo_index.setdefault(value, set()).add(index)
            for value in mmsis:
                self.mmsi_index.setdefault(value, set()).add(index)
            for value in calls:
                self.callsign_index.setdefault(value, set()).add(index)
            for name in names:
                self.name_choices.append((name, index))
        self.name_values = [item[0] for item in self.name_choices]

    def match(self, vessel: Mapping[str, Any], *, fuzzy_threshold: float = 0.88) -> list[dict[str, Any]]:
        if not 0.5 <= fuzzy_threshold <= 1:
            raise ValueError("fuzzy_threshold must be in [0.5,1]")
        v_imos = {re.sub(r"\D", "", x) for x in
                  _get(vessel, "imo", "identifiers.imo", "subject.identifiers.imo")
                  if len(re.sub(r"\D", "", x)) == 7}
        v_mmsis = {re.sub(r"\D", "", x) for x in
                   _get(vessel, "mmsi", "ssvid", "identifiers.mmsi", "subject.identifiers.mmsi")
                   if len(re.sub(r"\D", "", x)) == 9}
        v_names = _name_values(vessel)
        v_calls = {_norm(x) for x in _get(vessel, "callsign", "call_sign", "callsigns") if _norm(x)}
        v_flags = {_norm(x) for x in _get(vessel, "flag", "flag_current_believed", "flags") if _norm(x)}

        candidate_ids: set[int] = set()
        for value in v_imos:
            candidate_ids.update(self.imo_index.get(value, ()))
        for value in v_mmsis:
            candidate_ids.update(self.mmsi_index.get(value, ()))
        for value in v_calls:
            candidate_ids.update(self.callsign_index.get(value, ()))
        for name in v_names:
            if self.name_values:
                for _choice, _score, choice_index in process.extract(
                    name, self.name_values, scorer=fuzz.ratio, score_cutoff=70, limit=None
                ):
                    candidate_ids.add(self.name_choices[choice_index][1])

        matches = []
        for index in candidate_ids:
            record = self.records[index]
            s_imos, s_mmsis, s_names, s_calls, is_ship = self.metadata[index]
            if not is_ship:
                continue
            exact_mmsis = s_mmsis.intersection(v_mmsis)
            exact_imos = s_imos.intersection(v_imos)
            valid_imos = {value for value in exact_imos if _imo_valid(value)}
            invalid_imos = exact_imos - valid_imos
            exact_fields = []
            if exact_mmsis:
                exact_fields.append("mmsi")
            if valid_imos:
                exact_fields.append("imo")
            if exact_fields:
                matches.append(_result(record, "exact", 1.0, exact_fields))
                continue
            if invalid_imos:
                matches.append(_result(record, "review", 0.4, ["imo", "imo_checksum_invalid"]))
                continue

            fuzzy = []
            if s_names and v_names:
                score = max(difflib.SequenceMatcher(None, a, b).ratio()
                            for a in v_names for b in s_names)
                if score >= fuzzy_threshold:
                    fuzzy.append(("name_or_alias", score))
            if s_calls and v_calls and s_calls.intersection(v_calls):
                fuzzy.append(("callsign", 1.0))
            if fuzzy:
                best = max(score for _, score in fuzzy)
                matched = [field for field, score in fuzzy if score >= fuzzy_threshold]
                prior_flags = {_norm(x) for x in _get(record, "previous_flags", "subject.previous_flags")}
                if v_flags and prior_flags and not v_flags.intersection(prior_flags):
                    matched.append("flag_history_signal")
                confidence = min(0.95, 0.65 * best + 0.1 * min(len(matched)-1, 2))
                matches.append(_result(record, "fuzzy", confidence, matched))
        return sorted(matches, key=lambda x: (x["match_tier"] != "exact", -x["confidence_score"]))


def match_vessel_to_sanctions(vessel: Mapping[str, Any], sanctions: Iterable[Mapping[str, Any]],
                              *, fuzzy_threshold: float = 0.88) -> list[dict[str, Any]]:
    """Compatibility wrapper for callers that match one vessel at a time."""
    return SanctionsMatcher(sanctions).match(vessel, fuzzy_threshold=fuzzy_threshold)


def _result(record: Mapping[str, Any], tier: str, score: float, fields: list[str]) -> dict[str, Any]:
    return {
        "match_tier": tier,
        "confidence_score": round(score, 4),
        "matched_fields": sorted(set(fields)),
        "sanctions_record": dict(record),
        "raw_authority_fields": record.get("raw_source_record", dict(record)),
        "evidence_links": [record.get("source_url")] if record.get("source_url") else [],
        "human_review_required": True,
        "notice": "Research identity candidate only; verify against the issuing authority and primary records.",
    }
