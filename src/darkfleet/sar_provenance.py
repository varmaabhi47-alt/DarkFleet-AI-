"""Hash-backed provenance helpers for reproducible Sentinel-1 research runs."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


def sha256_file(path: str | Path) -> str:
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise FileNotFoundError(f"Cannot hash missing file: {file_path}")
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_sentinel1_provenance(
    *,
    manifest_path: str | Path,
    graph_path: str | Path,
    raster_path: str | Path,
    scene_id: str,
    acquired_at: str,
    map_projection: str,
    polarizations: str,
    dem_name: str,
    gpt_executable: str,
    snap_execution: dict[str, Any],
) -> dict[str, Any]:
    """Build a reproducibility record from actual inputs and produced artifacts."""
    manifest = Path(manifest_path).expanduser()
    graph = Path(graph_path).expanduser()
    raster = Path(raster_path).expanduser()
    return {
        "schema_version": "1.0",
        "scene_id": scene_id,
        "acquisition_start_utc": acquired_at,
        "source": {
            "provider": "Copernicus Data Space Ecosystem",
            "product_manifest_path": str(manifest.resolve()),
            "manifest_sha256": sha256_file(manifest),
        },
        "processing": {
            "software": "ESA SNAP Graph Processing Tool",
            "gpt_executable_requested": gpt_executable,
            "gpt_executable_resolved": snap_execution.get("command", [None])[0],
            "snap_version": snap_execution.get("snap_version"),
            "snap_version_status": "not_reported_by_execution_wrapper" if not snap_execution.get("snap_version") else "reported",
            "graph_path": str(graph.resolve()),
            "graph_sha256": sha256_file(graph),
            "map_projection": map_projection,
            "polarizations": [item.strip().upper() for item in polarizations.split(",") if item.strip()],
            "dem": dem_name,
            "operator_chain": "Read -> Apply-Orbit-File -> ThermalNoiseRemoval -> Remove-GRD-Border-Noise -> Calibration(Sigma0 linear) -> Terrain-Correction -> GeoTIFF",
        },
        "output": {
            "raster_path": str(raster.resolve()),
            "raster_bytes": raster.stat().st_size,
            "raster_sha256": sha256_file(raster),
        },
        "validation_boundary": (
            "Hashes establish file identity, not scientific validity. SNAP success and metadata QA do not "
            "prove correct radiometric calibration, geolocation accuracy, vessel detection or AIS identity."
        ),
    }
