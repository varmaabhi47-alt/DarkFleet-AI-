"""Conservative vessel identity comparison.

IMO is treated as the strongest available identifier when it passes the
published check-digit rule. MMSI is secondary and names are review-only.
This module resolves identity evidence; it does not assess sanctions risk.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping


def normalize_vessel_name(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    value = unicodedata.normalize("NFKC", value).casefold()
    value = "".join(ch if ch.isalnum() else " " for ch in value)
    normalized = " ".join(value.split())
    return normalized or None


def normalize_imo(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"[^0-9]", "", value)
    return digits if len(digits) == 7 else None


def is_valid_imo(value: str | None) -> bool:
    """Validate the seven-digit IMO number check digit."""
    imo = normalize_imo(value)
    if not imo:
        return False
    weighted_sum = sum(int(imo[index]) * (7 - index) for index in range(6))
    return weighted_sum % 10 == int(imo[6])


def normalize_mmsi(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"[^0-9]", "", value)
    return digits if len(digits) == 9 else None


def compare_vessels(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    """Return a transparent identity comparison, never a legal/risk conclusion."""
    left_imo = normalize_imo(left.get("imo"))
    right_imo = normalize_imo(right.get("imo"))
    left_imo_valid = is_valid_imo(left_imo)
    right_imo_valid = is_valid_imo(right_imo)

    if left_imo_valid and right_imo_valid:
        if left_imo == right_imo:
            return {
                "result": "strong_match",
                "confidence": "high",
                "basis": "same_valid_imo",
                "human_review_required": False,
                "evidence": {"left_imo": left_imo, "right_imo": right_imo},
            }
        return {
            "result": "identifier_conflict",
            "confidence": "high",
            "basis": "different_valid_imo_numbers",
            "human_review_required": True,
            "evidence": {"left_imo": left_imo, "right_imo": right_imo},
        }

    left_mmsi = normalize_mmsi(left.get("mmsi"))
    right_mmsi = normalize_mmsi(right.get("mmsi"))
    if left_mmsi and right_mmsi and left_mmsi == right_mmsi:
        return {
            "result": "possible_match",
            "confidence": "medium",
            "basis": "same_mmsi_without_two_valid_imo_numbers",
            "human_review_required": True,
            "evidence": {"mmsi": left_mmsi},
        }

    left_name = normalize_vessel_name(left.get("name"))
    right_name = normalize_vessel_name(right.get("name"))
    if left_name and right_name and left_name == right_name:
        return {
            "result": "name_only_candidate",
            "confidence": "low",
            "basis": "normalized_name_match_only",
            "human_review_required": True,
            "evidence": {"normalized_name": left_name},
        }

    return {
        "result": "no_match",
        "confidence": "none",
        "basis": "no_shared_reliable_identifier",
        "human_review_required": False,
        "evidence": {
            "left_imo_valid": left_imo_valid,
            "right_imo_valid": right_imo_valid,
            "left_mmsi_present": bool(left_mmsi),
            "right_mmsi_present": bool(right_mmsi),
        },
    }
