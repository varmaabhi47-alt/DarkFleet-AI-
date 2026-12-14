"""Run the local, single-scene Sentinel-1 to AIS research workflow."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any
from .sar_metadata import extract_sentinel1_acquisition_time
from .sar_preprocess import write_sentinel1_grd_graph
from .sar_execute import run_sentinel1_snap_graph
from .sar_qa import inspect_sentinel1_raster
from .sar_cfar import detect_sentinel1_cfar
from .sar_vessel_intel import associate_cfar_candidates_with_ais
from .sar_provenance import build_sentinel1_provenance


def run_sentinel1_scene_pipeline(
    manifest_path: str | Path, ais_path: str | Path, work_dir: str | Path, *,
    map_projection: str, polarizations: str = "VV,VH",
    dem_name: str = "Copernicus 30m Global DEM", gpt_executable: str = "gpt",
    timeout_seconds: int = 7200, band: int = 1, pfa: float = 1e-6,
    guard_cells: int = 2, reference_cells: int = 8,
    max_pixels: int = 1_000_000, max_distance_m: float = 1000.0,
    time_tolerance_minutes: float = 15.0,
) -> dict[str, Any]:
    """Execute graph -> SNAP -> metadata QA -> CFAR -> AIS association."""
    manifest = Path(manifest_path).expanduser().resolve()
    ais = Path(ais_path).expanduser().resolve()
    root = Path(work_dir).expanduser().resolve()
    if not manifest.is_file() or manifest.name.lower() != "manifest.safe":
        raise ValueError("manifest_path must be an existing SAFE manifest.safe")
    if not ais.is_file():
        raise FileNotFoundError(f"Normalized AIS JSONL does not exist: {ais}")
    if root.exists():
        if not root.is_dir() or any(root.iterdir()):
            raise FileExistsError(f"Work directory must be new or empty: {root}")
    else:
        root.mkdir(parents=True)
    acquired_at = extract_sentinel1_acquisition_time(manifest)
    scene_id = manifest.parent.name
    graph = root / "preprocess_graph.xml"
    raster = root / "sigma0_linear.tif"
    snap_log = root / "snap_execution.log"
    qa_path = root / "raster_qa.json"
    predictions = root / "cfar_candidates.geojson"
    associations = root / "sar_ais_associations.json"
    provenance_path = root / "scene_provenance.json"
    report_path = root / "pipeline_report.json"
    graph_report = write_sentinel1_grd_graph(
        manifest, raster, graph, map_projection=map_projection,
        polarizations=polarizations, dem_name=dem_name,
    )
    execution = run_sentinel1_snap_graph(
        graph, manifest, raster, snap_log, map_projection=map_projection,
        gpt_executable=gpt_executable, timeout_seconds=timeout_seconds,
    )
    qa = inspect_sentinel1_raster(raster)
    qa_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if qa.get("errors"):
        raise RuntimeError(f"Raster metadata QA failed; inspect {qa_path}")
    sampled_bands = qa.get("band_pixel_statistics")
    if sampled_bands is not None:
        if band < 1 or band > len(sampled_bands):
            raise ValueError(f"Requested CFAR band {band} is not present in the QA report")
        if not sampled_bands[band - 1].get("positive_intensity_compatible", False):
            raise RuntimeError(
                f"Selected band {band} is not compatible with the positive-linear-intensity "
                f"CFAR input contract; inspect {qa_path}. Confirm Sigma0 units and preprocessing."
            )
    detector = detect_sentinel1_cfar(
        raster, predictions, band=band, pfa=pfa, guard_cells=guard_cells,
        reference_cells=reference_cells, max_pixels=max_pixels, scene_id=scene_id,
    )
    association = associate_cfar_candidates_with_ais(
        predictions, ais, associations, scene_acquired_at=acquired_at,
        max_distance_m=max_distance_m, time_tolerance_minutes=time_tolerance_minutes,
    )
    provenance = build_sentinel1_provenance(
        manifest_path=manifest, graph_path=graph, raster_path=raster,
        scene_id=scene_id, acquired_at=acquired_at,
        map_projection=map_projection, polarizations=polarizations,
        dem_name=dem_name, gpt_executable=gpt_executable,
        snap_execution=execution,
    )
    provenance_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = {
        "status": "pipeline_completed_research_candidates_only",
        "scene_id": scene_id,
        "scene_acquired_at": acquired_at,
        "scene_acquisition_time_source": "SAFE_manifest_acquisitionPeriod_startTime",
        "manifest_path": str(manifest),
        "ais_path": str(ais),
        "work_dir": str(root),
        "steps": {
            "snap_graph": graph_report, "snap_execution": execution,
            "raster_metadata_qa": qa, "cfar_detection": detector,
            "ais_association": association,
        },
        "artifacts": {
            "graph": str(graph), "raster": str(raster), "snap_log": str(snap_log),
            "raster_qa": str(qa_path), "predictions": str(predictions),
            "associations": str(associations), "provenance": str(provenance_path),
        },
        "notice": (
            "Pipeline completion means only that software stages completed and produced outputs. "
            "CA-CFAR bright targets are unclassified candidates; AIS proximity or absence does not "
            "identify a vessel or establish AIS manipulation, sanctions status, or wrongdoing. "
            "File hashes support reproducibility but do not establish scientific validity."
        ),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
