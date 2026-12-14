"""Read authoritative acquisition timing from Sentinel-1 SAFE manifests."""
from __future__ import annotations
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path


def extract_sentinel1_acquisition_time(manifest_path: str | Path) -> str:
    """Return acquisitionPeriod/startTime as UTC ISO-8601; reject ambiguous/missing metadata."""
    path = Path(manifest_path).expanduser()
    if not path.is_file() or path.name.lower() != "manifest.safe":
        raise ValueError("manifest_path must point to an existing manifest.safe file")
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ValueError(f"Cannot parse Sentinel-1 manifest.safe: {exc}") from exc
    matches = []
    for period in root.iter():
        if period.tag.rsplit("}", 1)[-1] != "acquisitionPeriod":
            continue
        for child in period:
            if child.tag.rsplit("}", 1)[-1] == "startTime" and child.text:
                matches.append(child.text.strip())
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one acquisitionPeriod/startTime; found {len(matches)}")
    try:
        value = datetime.fromisoformat(matches[0].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Sentinel-1 acquisition startTime is not valid ISO-8601") from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Sentinel-1 acquisition startTime must include a timezone")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
