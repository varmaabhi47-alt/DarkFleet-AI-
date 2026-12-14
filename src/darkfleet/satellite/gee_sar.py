"""Optional Google Earth Engine Sentinel-1 research verifier.

Requires the optional 'gee' extra and an authorized GEE service account.
GEE thumbnails are small review aids; bright targets are not vessel identities.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

class GEEError(RuntimeError):
    pass

def _safe_error(exc: Exception) -> str:
    message=str(exc)
    message=re.sub(r"(?i)(access[_-]?token|api[_-]?key|token|key)=([^&\s]+)",r"\1=[REDACTED]",message)
    message=re.sub(r"https?://[^\s]+\?[^\s]+","[redacted URL]",message)
    return f"{type(exc).__name__}: {message}"

def _credentials(ee: Any, project: str) -> None:
    raw = os.getenv("GEE_SERVICE_ACCOUNT_JSON")
    email = os.getenv("GEE_SERVICE_ACCOUNT_EMAIL")
    if raw:
        info = json.loads(raw)
        email = email or info.get("client_email")
        if not email:
            raise GEEError("GEE service-account JSON is missing client_email")
        credentials = ee.ServiceAccountCredentials(email, key_data=raw)
        ee.Initialize(credentials, project=project)
        return
    key_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if email and key_path:
        credentials = ee.ServiceAccountCredentials(email, key_path)
        ee.Initialize(credentials, project=project)
        return
    raise GEEError("GEE_SERVICE_ACCOUNT_JSON or GEE_SERVICE_ACCOUNT_EMAIL plus GOOGLE_APPLICATION_CREDENTIALS is required")

def verify_events(events_path: str | Path, *, max_chips: int = 10,
                  output: str | Path = "data/processed/gee_verifications.json",
                  chip_dir: str | Path = "site/data/sar_chips",
                  ee_module: Any = None, environ: dict[str,str] | None = None) -> dict[str, Any]:
    env = os.environ if environ is None else environ
    if not 1 <= int(max_chips) <= 25:
        raise ValueError("max_chips must be between 1 and 25")
    project = env.get("GEE_PROJECT_ID")
    if not project:
        result = {"status":"skipped_missing_credentials","checked_at":datetime.now(timezone.utc).isoformat(),
                  "error":"GEE_PROJECT_ID is not configured","verifications":[]}
        _write(result, output)
        return result
    if ee_module is None:
        try:
            import ee as ee_module
        except ImportError:
            result = {"status":"skipped_dependency_missing","checked_at":datetime.now(timezone.utc).isoformat(),
                      "error":"Install darkfleet-ai[gee] to enable Earth Engine","verifications":[]}
            _write(result, output)
            return result
    try:
        if environ is not None:
            _credentials_with_env(ee_module, project, env)
        else:
            _credentials(ee_module, project)
    except Exception as exc:
        result = {"status":"error","checked_at":datetime.now(timezone.utc).isoformat(),
                  "error":"GEE authentication failed: "+_safe_error(exc),"verifications":[]}
        _write(result, output)
        return result

    source = Path(events_path)
    records = []
    try:
        lines = source.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        result = {"status":"error","checked_at":datetime.now(timezone.utc).isoformat(),
                  "error":"Cannot read event file: "+_safe_error(exc),"verifications":[]}
        _write(result, output)
        return result
    for line in lines:
        if line.strip():
            try: records.append(json.loads(line))
            except json.JSONDecodeError: continue
    # Prioritize events with actual numeric coordinates; grid-cell centres are approximate.
    candidates = []
    for item in records:
        lat = item.get("lat")
        lon = item.get("lon")
        pos = item.get("position") if isinstance(item.get("position"),dict) else {}
        lat = lat if lat is not None else pos.get("lat")
        lon = lon if lon is not None else pos.get("lon")
        try: lat, lon = float(lat), float(lon)
        except (TypeError, ValueError): continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            candidates.append((item,lat,lon))
    verifications, errors = [], []
    for item,lat,lon in candidates:
        if len(verifications) >= int(max_chips): break
        try:
            date_value = item.get("date") or item.get("start") or item.get("timestamp")
            if not date_value:
                raise GEEError("event has no source acquisition/event date; refusing to guess")
            day = str(date_value)[:10]
            point = ee_module.Geometry.Point([lon,lat])
            region = point.buffer(2500).bounds()
            water = ee_module.ImageCollection("MODIS/006/MOD44W").sort(
                "system:time_start", False).first().select("water_mask").bitwiseAnd(1).eq(1)
            for polarization in ("VV", "VH"):
                if len(verifications) >= int(max_chips): break
                collection = (ee_module.ImageCollection("COPERNICUS/S1_GRD")
                    .filterBounds(region)
                    .filterDate(day, (datetime.fromisoformat(day)+timedelta(days=1)).date().isoformat())
                    .filter(ee_module.Filter.eq("instrumentMode","IW"))
                    .filter(ee_module.Filter.listContains("transmitterReceiverPolarisation",polarization))
                    .sort("system:time_start",False))
                size = int(collection.size().getInfo())
                if size == 0:
                    errors.append({"event_id":item.get("id"),
                        "polarization":polarization,
                        "error":"no Sentinel-1 IW scene intersects the event date/AOI for this polarization"})
                    continue
                image = ee_module.Image(collection.first())
                backscatter = image.select(polarization).updateMask(water)
                local_mean = backscatter.focal_mean(radius=150, units="meters")
                local_std = backscatter.reduceNeighborhood(ee_module.Reducer.stdDev(),
                    ee_module.Kernel.square(radius=150,units="meters"))
                contrast = backscatter.subtract(local_mean).divide(local_std.max(0.1)).rename("local_contrast")
                stats = contrast.reduceRegion(reducer=ee_module.Reducer.max(),geometry=region,
                    scale=40,maxPixels=100000)
                peak = stats.get("local_contrast").getInfo()
                peak_value = float(peak) if peak is not None else None
                threshold = 3.0
                is_bright_candidate = peak_value is not None and peak_value >= threshold
                thumb = contrast.visualize(min=0,max=5,palette=["081b2c","2a7f9e","f6c85f","ffffff"]).getThumbURL({
                    "region":region,"dimensions":512,"format":"png"})
                folder = Path(chip_dir); folder.mkdir(parents=True,exist_ok=True)
                filename = f"gee_{len(verifications)+1:02d}_{polarization}_{int((lon+180)*1000)}_{int((lat+90)*1000)}.png"
                target = folder / filename
                try:
                    with urllib.request.urlopen(thumb,timeout=45) as response:
                        target.write_bytes(response.read())
                except Exception as download_exc:
                    raise GEEError(f"thumbnail download failed: {type(download_exc).__name__}") from None
                meta = image.toDictionary(["system:id","system:time_start","orbitProperties_pass",
                    "transmitterReceiverPolarisation","instrumentMode"]).getInfo()
                verifications.append({"status":"bright_target_candidate" if is_bright_candidate else "below_research_threshold",
                    "retrieved_at":datetime.now(timezone.utc).isoformat(),
                    "event":item,"latitude":lat,"longitude":lon,
                    "scene_id":meta.get("system:id"),"acquisition_time":datetime.fromtimestamp(
                        meta["system:time_start"]/1000,timezone.utc).isoformat() if meta.get("system:time_start") else None,
                    "orbit_pass":meta.get("orbitProperties_pass"),
                    "polarization":polarization,"scene_polarizations":meta.get("transmitterReceiverPolarisation"),
                    "ee_asset":"COPERNICUS/S1_GRD","local_contrast_peak":peak_value,
                    "local_contrast_threshold":threshold,"threshold_crossed":is_bright_candidate,
                    "thumbnail_path":"data/sar_chips/"+filename,
                    "thumbnail_url":"data/sar_chips/"+filename,
                    "source_url":"https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S1_GRD",
                    "water_mask":"MODIS/006/MOD44W water_mask bit 0 (global, 250m; archive ends 2015)",
                    "water_mask_source_url":"https://developers.google.com/earth-engine/datasets/catalog/MODIS_006_MOD44W",
                    "interpretation":"Water-masked local-contrast research indicator; not a confirmed vessel detection.",
                    "human_review_required":True})
        except Exception as exc:
            errors.append({"event_id":item.get("id"),"error":_safe_error(exc)})
    final_status = ("partial" if verifications and errors else "success" if verifications
                    else "error" if errors else "success_no_candidates")
    result = {"status":final_status,
        "retrieved_at":datetime.now(timezone.utc).isoformat(),"dataset":"COPERNICUS/S1_GRD",
        "verifications":verifications,"errors":errors,
        "notice":"Non-commercial research use only. GEE Sentinel-1 GRD is preprocessed by Google to Sigma0 dB and terrain corrected, but not radiometrically terrain flattened; this is not ESA SNAP processing. MOD44W is a historical coarse water mask (2000–2015 archive). Bright/local-contrast targets require human review and are not legal determinations."}
    _write(result,output)
    return result

def _credentials_with_env(ee: Any, project: str, env: dict[str,str]) -> None:
    raw=env.get("GEE_SERVICE_ACCOUNT_JSON")
    email=env.get("GEE_SERVICE_ACCOUNT_EMAIL")
    if raw:
        info=json.loads(raw); email=email or info.get("client_email")
        if not email: raise GEEError("service-account JSON missing client_email")
        ee.Initialize(ee.ServiceAccountCredentials(email,key_data=raw),project=project)
    elif email and env.get("GEE_SERVICE_ACCOUNT_KEY"):
        private_key=env["GEE_SERVICE_ACCOUNT_KEY"].replace("\\n","\n")
        key_data=json.dumps({"type":"service_account","client_email":email,
            "private_key":private_key,"token_uri":"https://oauth2.googleapis.com/token"})
        ee.Initialize(ee.ServiceAccountCredentials(email,key_data=key_data),project=project)
    elif email and env.get("GOOGLE_APPLICATION_CREDENTIALS"):
        ee.Initialize(ee.ServiceAccountCredentials(email,env["GOOGLE_APPLICATION_CREDENTIALS"]),project=project)
    else: raise GEEError("Configure GEE_SERVICE_ACCOUNT_JSON or GEE_SERVICE_ACCOUNT_EMAIL plus GEE_SERVICE_ACCOUNT_KEY")

def _write(value: dict[str,Any], path: str | Path) -> None:
    target=Path(path); target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
