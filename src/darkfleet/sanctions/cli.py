"""Command-line ingestion for official sanctions CSV and XML publications."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .normalize import normalize_csv_row, normalize_uk_row
from .ofac_xml import iter_ofac_sdn_xml
from .un_xml import iter_un_consolidated_xml
from .eu_xml import iter_eu_financial_sanctions_xml
from .australia_xlsx import ingest_australia_xlsx
from darkfleet.identity_history import build_vessel_history
from darkfleet.identity_graph import build_relationship_graph
from darkfleet.observations import validate_observations
from darkfleet.ais import normalize_ais_observations, detect_ais_track_anomalies
from darkfleet.track_store import store_ais_observations, get_track_store_summary, query_ais_track
from darkfleet.investigation import build_vessel_investigation
from darkfleet.satellite import discover_sentinel1_grd
from darkfleet.satellite_match import match_ais_to_sentinel1_scenes
from darkfleet.satellite_download import download_sentinel1_product
from darkfleet.sar_preprocess import write_sentinel1_grd_graph
from darkfleet.sar_execute import run_sentinel1_snap_graph
from darkfleet.sar_qa import inspect_sentinel1_raster
from darkfleet.sar_cfar import detect_sentinel1_cfar
from darkfleet.sar_evaluation import evaluate_sar_candidates
from darkfleet.sar_benchmark import evaluate_sar_benchmark
from darkfleet.sar_parameter_sweep import run_sar_parameter_sweep
from darkfleet.ossdd import inspect_ossdd_dataset, build_ossdd_coco
from darkfleet.ossdd_training import train_ossdd_detector
from darkfleet.ossdd_inference import run_ossdd_inference, evaluate_ossdd_predictions
from darkfleet.ossdd_comparison import run_ossdd_cfar_baseline, compare_ossdd_cfar_and_model
from darkfleet.sar_vessel_intel import associate_cfar_candidates_with_ais
from darkfleet.sar_metadata import extract_sentinel1_acquisition_time
from darkfleet.sar_pipeline import run_sentinel1_scene_pipeline
from darkfleet.safe_archive import extract_sentinel1_safe_archive, write_extraction_report


def download_text(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "DarkFleet-AI/0.1 (open-source research; contact via GitHub)"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(
            "utf-8-sig" if charset.lower().replace("_", "-") == "utf-8" else charset,
            errors="strict",
        )


def ingest_csv(
    source_id: str,
    jurisdiction: str,
    url: str,
    output: Path,
    *,
    normalizer: Callable[..., dict] = normalize_csv_row,
    skip_report_date: bool = False,
) -> int:
    text = download_text(url)
    csv_text = text
    if skip_report_date:
        lines = text.splitlines()
        first_content_index = next(
            (index for index, line in enumerate(lines)
             if line.lstrip("\ufeff").strip()),
            None,
        )
        if first_content_index is not None:
            first_line = lines[first_content_index].lstrip("\ufeff").strip()
            if first_line.lower().startswith("report date"):
                csv_text = "\n".join(lines[first_content_index + 1:])
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames or len(reader.fieldnames) < 2:
        raise ValueError("CSV header appears missing or malformed; refusing to ingest.")
    # Some mirrors/proxies preserve a UTF-8 BOM in the first column name,
    # and published CSV headers may include incidental surrounding spaces.
    # Canonicalize only header text; preserve original row values.
    reader.fieldnames = [
        str(name).lstrip("\ufeff").strip() if name is not None else name
        for name in reader.fieldnames
    ]
    normalized_headers = {str(name).strip().lower() for name in reader.fieldnames if name}
    # UK FCDO replaced the legacy "Individual, Entity, Ship" column with
    # "Type of entity". Accept either documented layout, but still require
    # the stable Unique ID and a usable subject-type column.
    has_subject_type = bool(
        {"individual, entity, ship", "type of entity"} & normalized_headers
    )
    if skip_report_date and ("unique id" not in normalized_headers or not has_subject_type):
        found = ", ".join(str(name) for name in reader.fieldnames if name)
        raise ValueError(
            "UK Sanctions List CSV headers do not match a supported UKSL schema; "
            "required 'Unique ID' and either 'Type of entity' or legacy "
            "'Individual, Entity, Ship'; "
            f"found [{found}]. Refusing to ingest."
        )

    retrieved_at = datetime.now(timezone.utc).isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with output.open("w", encoding="utf-8", newline="") as handle:
        for row in reader:
            if not row or not any(value and value.strip() for value in row.values() if isinstance(value, str)):
                continue
            record = normalizer(
                row,
                source_id=source_id,
                jurisdiction=jurisdiction,
                source_url=url,
                retrieved_at=retrieved_at,
            ) if normalizer is normalize_csv_row else normalizer(
                row, source_url=url, retrieved_at=retrieved_at
            )
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def ingest_ofac_xml(url: str, output: Path) -> int:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "DarkFleet-AI/0.1 (open-source research; contact via GitHub)"},
    )
    retrieved_at = datetime.now(timezone.utc).isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with urllib.request.urlopen(request, timeout=90) as response:
        with output.open("w", encoding="utf-8", newline="") as handle:
            for record in iter_ofac_sdn_xml(
                response, source_url=url, retrieved_at=retrieved_at
            ):
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
    if count == 0:
        raise ValueError("No SDN entries were found; refusing to treat an empty parse as success.")
    return count


def ingest_un_xml(url: str, output: Path) -> int:
    request = urllib.request.Request(url, headers={"User-Agent": "DarkFleet-AI/0.1 (open-source research)"})
    retrieved_at = datetime.now(timezone.utc).isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with urllib.request.urlopen(request, timeout=90) as response:
        with output.open("w", encoding="utf-8", newline="") as handle:
            for record in iter_un_consolidated_xml(response, source_url=url, retrieved_at=retrieved_at):
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
    if count == 0:
        raise ValueError("No UN individual/entity entries found; refusing empty success.")
    return count


def ingest_eu_xml(url: str, output: Path) -> int:
    request = urllib.request.Request(url, headers={"User-Agent": "DarkFleet-AI/0.1 (open-source compliance research)"})
    retrieved_at = datetime.now(timezone.utc).isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with urllib.request.urlopen(request, timeout=120) as response:
        with output.open("w", encoding="utf-8", newline="") as handle:
            for record in iter_eu_financial_sanctions_xml(response, source_url=url, retrieved_at=retrieved_at):
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
    if count == 0:
        raise ValueError("No EU sanctionEntity records found; refusing empty success.")
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest official sanctions data into provenance-preserving JSONL.")
    sub = parser.add_subparsers(dest="command", required=True)

    generic = sub.add_parser("ingest-csv", help="Ingest a headered CSV using generic field mapping")
    generic.add_argument("--source-id", required=True)
    generic.add_argument("--jurisdiction", required=True)
    generic.add_argument("--url", required=True)
    generic.add_argument("--output", type=Path, required=True)

    uk = sub.add_parser("ingest-uk-csv", help="Ingest the official UK Sanctions List CSV")
    uk.add_argument("--url", default="https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv")
    uk.add_argument("--output", type=Path, default=Path("data/processed/uk_sanctions_list.jsonl"))

    ofac = sub.add_parser("ingest-ofac-xml", help="Ingest the official OFAC SDN XML")
    ofac.add_argument("--url", default="https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML")
    ofac.add_argument("--output", type=Path, default=Path("data/processed/ofac_sdn.jsonl"))

    un = sub.add_parser("ingest-un-xml", help="Ingest UN Security Council Consolidated List XML")
    un.add_argument("--url", default="https://scsanctions.un.org/resources/xml/en/consolidated.xml")
    un.add_argument("--output", type=Path, default=Path("data/processed/un_sc_consolidated.jsonl"))

    australia = sub.add_parser("ingest-australia-xlsx", help="Ingest official Australian DFAT vessel designations")
    australia.add_argument("--url", default="https://www.dfat.gov.au/sites/default/files/Australian_Sanctions_Consolidated_List.xlsx")
    australia.add_argument("--output", type=Path, default=Path("data/processed/australia_sanctions_vessels.jsonl"))

    eu = sub.add_parser("ingest-eu-xml", help="Ingest the European Commission financial-sanctions XML 1.1")
    eu.add_argument("--url", default="https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw")
    eu.add_argument("--output", type=Path, default=Path("data/processed/eu_financial_sanctions.jsonl"))

    sentinel = sub.add_parser("discover-sentinel1", help="Discover Sentinel-1 GRD catalogue scenes for a bbox and time interval")
    sentinel.add_argument("--bbox", required=True, help="min_lon,min_lat,max_lon,max_lat in WGS84")
    sentinel.add_argument("--datetime", required=True, help="ISO-8601 interval start/end, e.g. 2026-01-01T00:00:00Z/2026-01-31T23:59:59Z")
    sentinel.add_argument("--limit", type=int, default=50)
    sentinel.add_argument("--output", type=Path, default=Path("data/processed/sentinel1_catalogue.json"))

    satdownload = sub.add_parser("download-sentinel1", help="LEGACY/EXPERIMENTAL local path: download Sentinel-1 product; not used by GFW/GEE automation")
    satdownload.add_argument("--product-name", required=True, help="Exact product name, normally the STAC item id")
    satdownload.add_argument("--output", type=Path, required=True, help="New output path; existing files are never overwritten")
    satdownload.add_argument("--max-bytes", type=int, default=2 * 1024 * 1024 * 1024, help="Maximum download size (default 2 GiB)")

    safeextract = sub.add_parser("extract-sentinel1-safe", help="LEGACY/EXPERIMENTAL local path: extract Sentinel-1 SAFE ZIP; not used by GFW/GEE automation")
    safeextract.add_argument("--archive", type=Path, required=True)
    safeextract.add_argument("--output-dir", type=Path, required=True)
    safeextract.add_argument("--max-uncompressed-bytes", type=int, default=20 * 1024 * 1024 * 1024)
    safeextract.add_argument("--max-files", type=int, default=100000)
    safeextract.add_argument("--max-compression-ratio", type=float, default=500.0)
    safeextract.add_argument("--report", type=Path, default=Path("data/processed/safe_extraction.json"))

    sarprep = sub.add_parser("prepare-sentinel1-snap", help="LEGACY/EXPERIMENTAL: generate local ESA SNAP graph; GEE is preferred for research-stage preprocessing")
    sarprep.add_argument("--manifest", type=Path, required=True, help="Path to manifest.safe inside the extracted SAFE product")
    sarprep.add_argument("--output-geotiff", type=Path, required=True, help="New output GeoTIFF path for the generated graph")
    sarprep.add_argument("--graph", type=Path, required=True, help="New SNAP graph XML path")
    sarprep.add_argument("--map-projection", required=True, help="Explicit local projected EPSG code, e.g. EPSG:32631")
    sarprep.add_argument("--polarizations", default="VV,VH", help="Comma-separated available bands: VV,VH,HH,HV")
    sarprep.add_argument("--dem-name", default="Copernicus 30m Global DEM", help="SNAP DEM name; choose one supported by your SNAP installation")

    sarexec = sub.add_parser("run-sentinel1-snap", help="LEGACY/EXPERIMENTAL: execute local ESA SNAP; not used by the automated GFW/GEE pipeline")
    sarexec.add_argument("--manifest", type=Path, required=True, help="Path to manifest.safe")
    sarexec.add_argument("--graph", type=Path, required=True, help="Prepared SNAP graph XML")
    sarexec.add_argument("--output-geotiff", type=Path, required=True, help="New output GeoTIFF path")
    sarexec.add_argument("--log", type=Path, required=True, help="New execution log path")
    sarexec.add_argument("--map-projection", required=True, help="Same projected EPSG code used to generate the graph")
    sarexec.add_argument("--gpt-executable", default="gpt", help="SNAP GPT executable or absolute path")
    sarexec.add_argument("--timeout-seconds", type=int, default=7200, help="Execution timeout, 1-86400 seconds")

    sarqa = sub.add_parser("inspect-sentinel1-raster", help="LEGACY/EXPERIMENTAL local GeoTIFF QA; not required by the GFW/GEE pipeline")
    sarqa.add_argument("--input", type=Path, required=True, help="Processed Sentinel-1 GeoTIFF")
    sarqa.add_argument("--output", type=Path, default=Path("data/processed/sar_raster_qa.json"))
    sarqa.add_argument("--max-sample-pixels", type=int, default=1000000, help="Maximum deterministic sample pixels per band")

    cfar = sub.add_parser("detect-sentinel1-cfar", help="LEGACY/EXPERIMENTAL local CA-CFAR; GEE local-contrast review is the optional cloud path")
    cfar.add_argument("--input", type=Path, required=True)
    cfar.add_argument("--output", type=Path, required=True)
    cfar.add_argument("--band", type=int, default=1)
    cfar.add_argument("--pfa", type=float, default=1e-6)
    cfar.add_argument("--guard-cells", type=int, default=2)
    cfar.add_argument("--reference-cells", type=int, default=8)
    cfar.add_argument("--max-pixels", type=int, default=1000000)
    cfar.add_argument("--max-candidates", type=int, default=100000)
    cfar.add_argument("--min-cluster-pixels", type=int, default=1)
    cfar.add_argument("--scene-id", help="Optional exact Sentinel-1 scene/product ID to preserve in output metadata")

    sarais = sub.add_parser("associate-sar-candidates-ais", help="LEGACY/EXPERIMENTAL: associate local CA-CFAR candidates with AIS; not vessel identification")
    sarais.add_argument("--predictions", type=Path, required=True, help="CA-CFAR GeoJSON FeatureCollection")
    sarais.add_argument("--ais-file", type=Path, required=True, help="Normalized AIS JSONL")
    scene_time = sarais.add_mutually_exclusive_group(required=True)
    scene_time.add_argument("--scene-acquired-at", help="Scene acquisition timestamp, timezone-aware ISO-8601")
    scene_time.add_argument("--manifest", type=Path, help="Extract acquisitionPeriod/startTime from Sentinel-1 manifest.safe")
    sarais.add_argument("--max-distance-m", type=float, default=1000.0)
    sarais.add_argument("--time-tolerance-minutes", type=float, default=15.0)
    sarais.add_argument("--output", type=Path, default=Path("data/processed/sar_ais_associations.json"))

    sarpipeline = sub.add_parser("run-sentinel1-scene-pipeline", help="LEGACY/EXPERIMENTAL local-only SAFE -> SNAP -> QA -> CFAR -> AIS workflow; excluded from daily automation")
    sarpipeline.add_argument("--manifest", type=Path, required=True, help="Extracted Sentinel-1 SAFE manifest.safe")
    sarpipeline.add_argument("--ais-file", type=Path, required=True, help="Normalized AIS JSONL input")
    sarpipeline.add_argument("--work-dir", type=Path, required=True, help="New or empty output directory")
    sarpipeline.add_argument("--map-projection", required=True, help="Projected EPSG CRS suitable for this scene")
    sarpipeline.add_argument("--polarizations", default="VV,VH")
    sarpipeline.add_argument("--dem-name", default="Copernicus 30m Global DEM")
    sarpipeline.add_argument("--gpt-executable", default="gpt")
    sarpipeline.add_argument("--timeout-seconds", type=int, default=7200)
    sarpipeline.add_argument("--band", type=int, default=1)
    sarpipeline.add_argument("--pfa", type=float, default=1e-6)
    sarpipeline.add_argument("--guard-cells", type=int, default=2)
    sarpipeline.add_argument("--reference-cells", type=int, default=8)
    sarpipeline.add_argument("--max-pixels", type=int, default=1000000)
    sarpipeline.add_argument("--max-distance-m", type=float, default=1000.0)
    sarpipeline.add_argument("--time-tolerance-minutes", type=float, default=15.0)

    sareval = sub.add_parser("evaluate-sentinel1-cfar", help="Evaluate one scene's GeoJSON candidates against labelled vessel-centre points")
    sareval.add_argument("--predictions", type=Path, required=True, help="CFAR candidate GeoJSON FeatureCollection")
    sareval.add_argument("--annotations", type=Path, required=True, help="Ground-truth vessel-centre GeoJSON FeatureCollection")
    sareval.add_argument("--scene-id", required=True, help="Exact acquisition scene ID; keep scenes separated across dataset splits")
    sareval.add_argument("--annotation-source", required=True, help="Dataset/annotation source name or URL")
    sareval.add_argument("--annotation-license", required=True, help="License or terms applicable to the annotations")
    sareval.add_argument("--max-distance-m", type=float, default=100.0, help="Maximum point-match distance in metres")
    sareval.add_argument("--surveyed-area-km2", type=float, help="Optional documented exhaustively surveyed area; enables false alarms/km2")
    sareval.add_argument("--output", type=Path, default=Path("data/processed/sar_evaluation.json"))

    sarbench = sub.add_parser("benchmark-sentinel1-cfar", help="Aggregate scene-separated labelled SAR candidate evaluations")
    sarbench.add_argument("--manifest", type=Path, required=True, help="JSON manifest listing predictions, annotations and scene split")
    sarbench.add_argument("--split", default="test", help="Only evaluate scenes assigned to this split (default: test)")
    sarbench.add_argument("--max-distance-m", type=float, default=100.0, help="Default point-match tolerance in metres")
    sarbench.add_argument("--output", type=Path, default=Path("data/processed/sar_benchmark.json"))

    sarsweep = sub.add_parser("sweep-sentinel1-cfar", help="Run a bounded CA-CFAR parameter grid across labelled scenes")
    sarsweep.add_argument("--manifest", type=Path, required=True, help="JSON manifest with scene rasters, annotations and parameter_grid")
    sarsweep.add_argument("--output-dir", type=Path, required=True, help="New output directory; existing directories are not reused")
    sarsweep.add_argument("--split", default="validation", help="Only evaluate this split (default: validation)")
    sarsweep.add_argument("--max-configurations", type=int, default=25)
    sarsweep.add_argument("--max-scenes", type=int, default=20)
    sarsweep.add_argument("--max-distance-m", type=float, default=100.0)
    sarsweep.add_argument("--max-pixels", type=int, default=1000000)
    sarsweep.add_argument("--max-candidates", type=int, default=100000)

    ossdd = sub.add_parser("inspect-ossdd", help="Validate OSSDD chip files and pixel-space ship annotations for non-commercial research")
    ossdd.add_argument("--dataset-root", type=Path, required=True)
    ossdd.add_argument("--split", choices=["all", "train", "val", "test"], default="all")
    ossdd.add_argument("--polarization", choices=["VV", "VH"], default="VV")
    ossdd.add_argument("--max-chips", type=int, default=5000)
    ossdd.add_argument("--verify-raster", action="store_true", help="Read each GeoTIFF and validate dimensions, band count, float32 values and basic pixel statistics; requires .[sar]")
    ossdd.add_argument("--output", type=Path, default=Path("data/processed/ossdd_manifest.json"))

    coco = sub.add_parser("export-ossdd-coco", help="Export validated OSSDD AABB labels as COCO JSON for model experiments")
    coco.add_argument("--dataset-root", type=Path, required=True)
    coco.add_argument("--split", choices=["all", "train", "val", "test"], default="all")
    coco.add_argument("--polarization", choices=["VV", "VH"], default="VV")
    coco.add_argument("--max-chips", type=int, default=5000)
    coco.add_argument("--verify-raster", action="store_true", help="Validate source GeoTIFFs while exporting")
    coco.add_argument("--output", type=Path, default=Path("data/processed/ossdd_coco.json"))

    trainml = sub.add_parser("train-ossdd-detector", help="Train bounded research-only Faster R-CNN baseline from separate OSSDD train/validation COCO exports")
    trainml.add_argument("--dataset-root", type=Path, required=True)
    trainml.add_argument("--train-coco", type=Path, required=True)
    trainml.add_argument("--val-coco", type=Path, required=True)
    trainml.add_argument("--checkpoint", type=Path, required=True)
    trainml.add_argument("--output", type=Path, default=Path("data/processed/ossdd_training_report.json"))
    trainml.add_argument("--epochs", type=int, default=3)
    trainml.add_argument("--batch-size", type=int, default=2)
    trainml.add_argument("--max-images", type=int, default=500)
    trainml.add_argument("--learning-rate", type=float, default=0.0005)
    trainml.add_argument("--seed", type=int, default=42)
    trainml.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")

    inferml = sub.add_parser("infer-ossdd-detector", help="Run a trained OSSDD detector on a validation or test chip manifest")
    inferml.add_argument("--dataset-root", type=Path, required=True)
    inferml.add_argument("--coco", type=Path, required=True)
    inferml.add_argument("--checkpoint", type=Path, required=True)
    inferml.add_argument("--output", type=Path, required=True)
    inferml.add_argument("--batch-size", type=int, default=2)
    inferml.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    inferml.add_argument("--score-floor", type=float, default=0.001)
    inferml.add_argument("--max-detections", type=int, default=300)

    evalml = sub.add_parser("evaluate-ossdd-detector", help="Calculate pixel-space AP50 and threshold metrics against OSSDD annotations")
    evalml.add_argument("--predictions", type=Path, required=True)
    evalml.add_argument("--annotations", type=Path, required=True)
    evalml.add_argument("--score-threshold", type=float, default=0.5)
    evalml.add_argument("--iou-threshold", type=float, default=0.5)
    evalml.add_argument("--output", type=Path, default=Path("data/processed/ossdd_evaluation.json"))

    cfarml = sub.add_parser("run-ossdd-cfar", help="Run pixel-only CA-CFAR on the same OSSDD validation/test chips")
    cfarml.add_argument("--dataset-root", type=Path, required=True)
    cfarml.add_argument("--annotations", type=Path, required=True)
    cfarml.add_argument("--band", type=int, default=1)
    cfarml.add_argument("--pfa", type=float, default=1e-6)
    cfarml.add_argument("--guard-cells", type=int, default=2)
    cfarml.add_argument("--reference-cells", type=int, default=8)
    cfarml.add_argument("--max-detections-per-chip", type=int, default=300)
    cfarml.add_argument("--output", type=Path, required=True)

    compareml = sub.add_parser("compare-ossdd-cfar-model", help="Compare CFAR and Faster R-CNN on identical OSSDD validation/test chips")
    compareml.add_argument("--annotations", type=Path, required=True)
    compareml.add_argument("--model-predictions", type=Path, required=True)
    compareml.add_argument("--cfar-predictions", type=Path, required=True)
    compareml.add_argument("--distance-tolerance-pixels", type=float, default=10.0)
    compareml.add_argument("--model-score-threshold", type=float, default=0.5)
    compareml.add_argument("--max-cfar-candidates-per-chip", type=int, default=300)
    compareml.add_argument("--output", type=Path, default=Path("data/processed/ossdd_model_vs_cfar.json"))

    satmatch = sub.add_parser("compare-sentinel1-ais", help="Find AIS reports spatially/temporally overlapping Sentinel-1 scene footprints")
    satmatch.add_argument("--ais-file", type=Path, required=True, help="Normalized AIS JSONL file")
    satmatch.add_argument("--catalogue-file", type=Path, required=True, help="JSON report from discover-sentinel1")
    satmatch.add_argument("--time-tolerance-minutes", type=float, default=15.0)
    satmatch.add_argument("--output", type=Path, default=Path("data/processed/sentinel1_ais_overlaps.json"))

    ais = sub.add_parser("process-ais-jsonl", help="Normalize decoded AIS JSONL and screen reporting gaps/position jumps")
    ais.add_argument("--input", type=Path, required=True)
    ais.add_argument("--output", type=Path, default=Path("data/processed/ais_screening.json"))
    ais.add_argument("--gap-hours", type=float, default=6.0)
    ais.add_argument("--max-speed-knots", type=float, default=60.0)

    store_ais = sub.add_parser("store-ais-jsonl", help="Normalize decoded AIS JSONL and persist vessel tracks in SQLite")
    store_ais.add_argument("--input", type=Path, required=True)
    store_ais.add_argument("--database", type=Path, default=Path("data/darkfleet.sqlite3"))
    store_ais.add_argument("--output", type=Path, default=Path("data/processed/ais_store_report.json"))

    investigate = sub.add_parser("investigate-vessel", help="Build a vessel track and sanctions evidence report by exact MMSI")
    investigate.add_argument("--mmsi", required=True)
    investigate.add_argument("--imo", help="Optional valid IMO number to attach identity history")
    investigate.add_argument("--identity-history-file", type=Path, action="append", default=[],
                             help="JSONL source observations containing IMO and reported identity fields")
    investigate.add_argument("--database", type=Path, default=Path("data/darkfleet.sqlite3"))
    investigate.add_argument("--sanctions-file", type=Path, action="append", default=[], help="Sanctions JSONL file; may be supplied more than once")
    investigate.add_argument("--limit", type=int, default=1000)
    investigate.add_argument("--output", type=Path, default=Path("data/processed/vessel_investigation.json"))
    validate = sub.add_parser("validate-observations", help="Validate source provenance, timestamps and IMO identifiers in observation JSONL")
    validate.add_argument("--input", type=Path, required=True)
    validate.add_argument("--output", type=Path, default=Path("data/processed/observation_validation.json"))

    graph = sub.add_parser("build-relationship-graph", help="Build a source-backed vessel/company relationship graph from observation JSONL")
    graph.add_argument("--input", type=Path, required=True)
    graph.add_argument("--output", type=Path, default=Path("data/processed/relationship_graph.json"))

    history = sub.add_parser("build-vessel-history", help="Build source-backed vessel history from observation JSONL")
    history.add_argument("--input", type=Path, required=True,
                         help="JSONL observations with imo, observed_at, source_id and source_url")
    history.add_argument("--output", type=Path, default=Path("data/processed/vessel_history.json"))


    gfw = sub.add_parser("fetch-gfw", help="Fetch GFW v3 unmatched SAR grid cells plus encounter, loitering and AIS-gap events")
    gfw.add_argument("--bbox", required=True, help="WGS84 min_lon,min_lat,max_lon,max_lat")
    gfw.add_argument("--days", type=int, default=7)
    gfw.add_argument("--output", type=Path, default=Path("data/processed/gfw_events.jsonl"))

    gee = sub.add_parser("verify-gee-sar", help="Verify event locations against preprocessed GEE Sentinel-1 GRD")
    gee.add_argument("--events", type=Path, required=True)
    gee.add_argument("--max-chips", type=int, default=10)
    gee.add_argument("--output", type=Path, default=Path("data/processed/gee_verifications.json"))

    report = sub.add_parser("build-report", help="Build provenance-preserving static dashboard report")
    report.add_argument("--gfw-jsonl", type=Path, required=True)
    report.add_argument("--gee-json", type=Path)
    report.add_argument("--sanctions-file", type=Path, action="append", default=[])
    report.add_argument("--output", type=Path, default=Path("site/data/latest_report.json"))

    resolve = sub.add_parser("resolve-identities", help="Resolve vessel evidence against sanctions JSONL")
    resolve.add_argument("--vessels-jsonl", type=Path, required=True)
    resolve.add_argument("--sanctions-file", type=Path, action="append", required=True)
    resolve.add_argument("--output", type=Path, default=Path("data/processed/identity_matches.json"))

    brief = sub.add_parser("ai-brief", help="Generate evidence-only optional AI or deterministic compliance briefs")
    brief.add_argument("--input", type=Path, required=True)
    brief.add_argument("--output", type=Path, default=Path("data/processed/ai_briefs.json"))

    args = parser.parse_args(argv)
    try:
        if args.command == "ingest-australia-xlsx":
            count = ingest_australia_xlsx(args.url, args.output)
        elif args.command == "fetch-gfw":
            from darkfleet.satellite.gfw import fetch_all
            result = fetch_all(args.bbox, args.days)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("w", encoding="utf-8") as handle:
                handle.write(json.dumps({"_meta": True, "status": result.get("status"),
                    "retrieved_at": result.get("retrieved_at"), "sources": result.get("sources"),
                    "error": result.get("error")}, ensure_ascii=False) + "\n")
                for row in result.get("records", []):
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            count = result.get("record_count", 0)
        elif args.command == "verify-gee-sar":
            from darkfleet.satellite.gee_sar import verify_events
            result = verify_events(args.events, max_chips=args.max_chips, output=args.output)
            count = len(result.get("verifications", []))
        elif args.command == "build-report":
            from darkfleet.reports.builder import build_report
            rows = []
            gfw_status = "not_run"
            with args.gfw_jsonl.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        row = json.loads(line)
                        if row.get("_meta"): gfw_status = row.get("status", "error")
                        else: rows.append(row)
            gee_data = json.loads(args.gee_json.read_text(encoding="utf-8")) if args.gee_json and args.gee_json.exists() else None
            result = build_report(gfw={"status":gfw_status,"records":rows}, gee=gee_data,
                                  sanctions_files=args.sanctions_file, output=args.output)
            count = len(rows)
        elif args.command == "resolve-identities":
            from darkfleet.identity_resolution import match_vessel_to_sanctions
            sanctions = []
            for path in args.sanctions_file:
                sanctions.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
            vessels = [json.loads(line) for line in args.vessels_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
            result = {"matches":[{"vessel":v,"matches":match_vessel_to_sanctions(v,sanctions)}
                for v in vessels], "notice":"Identity candidates require human review; not legal determinations."}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
            count = sum(len(x["matches"]) for x in result["matches"])
        elif args.command == "ai-brief":
            from darkfleet.reports.ai_brief import write_briefs
            result = write_briefs(args.input, args.output)
            count = len(result.get("briefs", []))
        elif args.command == "ingest-uk-csv":
            count = ingest_csv("uk_sanctions_list", "GB", args.url, args.output, normalizer=normalize_uk_row, skip_report_date=True)
        elif args.command == "ingest-ofac-xml":
            count = ingest_ofac_xml(args.url, args.output)
        elif args.command == "ingest-un-xml":
            count = ingest_un_xml(args.url, args.output)
        elif args.command == "ingest-eu-xml":
            count = ingest_eu_xml(args.url, args.output)
        elif args.command == "discover-sentinel1":
            try:
                bbox = [float(part.strip()) for part in args.bbox.split(",")]
            except ValueError as exc:
                raise ValueError("--bbox must be four comma-separated numeric coordinates") from exc
            result = discover_sentinel1_grd(bbox, args.datetime, limit=args.limit)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["returned_count"]
        elif args.command == "download-sentinel1":
            result = download_sentinel1_product(args.product_name, args.output, max_bytes=args.max_bytes)
            count = result["bytes"]
        elif args.command == "extract-sentinel1-safe":
            result = extract_sentinel1_safe_archive(
                args.archive, args.output_dir,
                max_uncompressed_bytes=args.max_uncompressed_bytes,
                max_files=args.max_files,
                max_compression_ratio=args.max_compression_ratio,
            )
            write_extraction_report(result, args.report)
            count = result["file_count"]
        elif args.command == "prepare-sentinel1-snap":
            result = write_sentinel1_grd_graph(
                args.manifest, args.output_geotiff, args.graph,
                map_projection=args.map_projection, polarizations=args.polarizations,
                dem_name=args.dem_name,
            )
            count = 1
        elif args.command == "run-sentinel1-snap":
            result = run_sentinel1_snap_graph(
                args.graph, args.manifest, args.output_geotiff, args.log,
                map_projection=args.map_projection,
                gpt_executable=args.gpt_executable,
                timeout_seconds=args.timeout_seconds,
            )
            count = result["output_bytes"]
        elif args.command == "inspect-sentinel1-raster":
            result = inspect_sentinel1_raster(args.input, max_sample_pixels=args.max_sample_pixels)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["band_count"]
        elif args.command == "detect-sentinel1-cfar":
            detector_options = {
                "band": args.band, "pfa": args.pfa,
                "guard_cells": args.guard_cells, "reference_cells": args.reference_cells,
                "max_pixels": args.max_pixels, "max_candidates": args.max_candidates,
                "min_cluster_pixels": args.min_cluster_pixels,
            }
            if args.scene_id is not None:
                detector_options["scene_id"] = args.scene_id
            result = detect_sentinel1_cfar(args.input, args.output, **detector_options)
            count = result["cluster_count"]
        elif args.command == "associate-sar-candidates-ais":
            acquired_at = args.scene_acquired_at if args.scene_acquired_at else extract_sentinel1_acquisition_time(args.manifest)
            result = associate_cfar_candidates_with_ais(
                args.predictions, args.ais_file, args.output,
                scene_acquired_at=acquired_at,
                max_distance_m=args.max_distance_m,
                time_tolerance_minutes=args.time_tolerance_minutes,
            )
            count = result["candidate_count"]
        elif args.command == "run-sentinel1-scene-pipeline":
            result = run_sentinel1_scene_pipeline(
                args.manifest, args.ais_file, args.work_dir,
                map_projection=args.map_projection, polarizations=args.polarizations,
                dem_name=args.dem_name, gpt_executable=args.gpt_executable,
                timeout_seconds=args.timeout_seconds, band=args.band, pfa=args.pfa,
                guard_cells=args.guard_cells, reference_cells=args.reference_cells,
                max_pixels=args.max_pixels, max_distance_m=args.max_distance_m,
                time_tolerance_minutes=args.time_tolerance_minutes,
            )
            count = result["steps"]["cfar_detection"]["cluster_count"]
        elif args.command == "evaluate-sentinel1-cfar":
            result = evaluate_sar_candidates(
                args.predictions, args.annotations, scene_id=args.scene_id,
                annotation_source=args.annotation_source, annotation_license=args.annotation_license,
                max_distance_m=args.max_distance_m, surveyed_area_km2=args.surveyed_area_km2,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["summary"]["true_positive_matches"]
        elif args.command == "benchmark-sentinel1-cfar":
            result = evaluate_sar_benchmark(
                args.manifest, required_split=args.split,
                default_max_distance_m=args.max_distance_m,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["scene_count"]
        elif args.command == "sweep-sentinel1-cfar":
            result = run_sar_parameter_sweep(
                args.manifest, args.output_dir, required_split=args.split,
                max_configurations=args.max_configurations, max_scenes=args.max_scenes,
                max_distance_m=args.max_distance_m, max_pixels=args.max_pixels,
                max_candidates=args.max_candidates,
            )
            count = result["configuration_count"]
        elif args.command == "inspect-ossdd":
            result = inspect_ossdd_dataset(args.dataset_root, split=args.split,
                                           polarization=args.polarization, max_chips=args.max_chips,
                                           verify_rasters=args.verify_raster)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["inspected_chip_count"]
        elif args.command == "export-ossdd-coco":
            result = build_ossdd_coco(args.dataset_root, split=args.split,
                                      polarization=args.polarization, max_chips=args.max_chips,
                                      verify_rasters=args.verify_raster)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = len(result["images"])
        elif args.command == "train-ossdd-detector":
            result = train_ossdd_detector(
                args.dataset_root, args.train_coco, args.val_coco, args.checkpoint, args.output,
                epochs=args.epochs, batch_size=args.batch_size, max_images=args.max_images,
                learning_rate=args.learning_rate, seed=args.seed, device=args.device,
            )
            count = len(result["history"])
        elif args.command == "infer-ossdd-detector":
            result = run_ossdd_inference(
                args.dataset_root, args.coco, args.checkpoint, args.output,
                batch_size=args.batch_size, device=args.device,
                score_floor=args.score_floor, max_detections=args.max_detections,
            )
            count = len(result["predictions"])
        elif args.command == "evaluate-ossdd-detector":
            result = evaluate_ossdd_predictions(
                args.predictions, args.annotations,
                score_threshold=args.score_threshold, iou_threshold=args.iou_threshold,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["image_count"]
        elif args.command == "run-ossdd-cfar":
            result = run_ossdd_cfar_baseline(
                args.dataset_root, args.annotations, args.output, band=args.band,
                pfa=args.pfa, guard_cells=args.guard_cells, reference_cells=args.reference_cells,
                max_detections_per_chip=args.max_detections_per_chip,
            )
            count = len(result["predictions"])
        elif args.command == "compare-ossdd-cfar-model":
            result = compare_ossdd_cfar_and_model(
                args.annotations, args.model_predictions, args.cfar_predictions, args.output,
                distance_tolerance_pixels=args.distance_tolerance_pixels,
                model_score_threshold=args.model_score_threshold,
                max_cfar_candidates_per_chip=args.max_cfar_candidates_per_chip,
            )
            count = result["image_count"]
        elif args.command == "compare-sentinel1-ais":
            ais_records = []
            with args.ais_file.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            ais_records.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid AIS JSON on line {line_number}: {exc}") from exc
            catalogue = json.loads(args.catalogue_file.read_text(encoding="utf-8"))
            if not isinstance(catalogue, dict) or not isinstance(catalogue.get("items"), list):
                raise ValueError("Catalogue file must contain an items array from discover-sentinel1")
            result = match_ais_to_sentinel1_scenes(
                ais_records, catalogue["items"],
                time_tolerance_minutes=args.time_tolerance_minutes,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["candidate_overlap_count"]
        elif args.command == "process-ais-jsonl":
            records = []
            with args.input.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            records.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            normalized = normalize_ais_observations(records)
            screening = detect_ais_track_anomalies(
                normalized["observations"], gap_hours=args.gap_hours,
                max_speed_knots=args.max_speed_knots,
            )
            result = {"normalization": normalized, "track_screening": screening}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = normalized["summary"]["accepted_count"]
        elif args.command == "store-ais-jsonl":
            records = []
            with args.input.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            records.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            normalized = normalize_ais_observations(records)
            stored = store_ais_observations(args.database, normalized["observations"])
            store_summary = get_track_store_summary(args.database)
            result = {
                "normalization": normalized["summary"],
                "storage": stored,
                "store_summary": store_summary,
                "database": str(args.database),
                "notice": "Stored AIS reports are source-reported observations, not verified vessel locations.",
            }
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = stored["inserted_count"]
        elif args.command == "investigate-vessel":
            track = query_ais_track(args.database, args.mmsi, limit=args.limit)
            sanctions_records = []
            for source_file in args.sanctions_file:
                with source_file.open("r", encoding="utf-8") as handle:
                    for line_number, line in enumerate(handle, 1):
                        if line.strip():
                            try:
                                sanctions_records.append(json.loads(line))
                            except json.JSONDecodeError as exc:
                                raise ValueError(f"Invalid JSON in {source_file} line {line_number}: {exc}") from exc
            identity_observations = []
            for source_file in args.identity_history_file:
                with source_file.open("r", encoding="utf-8") as handle:
                    for line_number, line in enumerate(handle, 1):
                        if line.strip():
                            try:
                                identity_observations.append(json.loads(line))
                            except json.JSONDecodeError as exc:
                                raise ValueError(f"Invalid JSON in {source_file} line {line_number}: {exc}") from exc
            result = build_vessel_investigation(
                args.mmsi, track, sanctions_records, imo=args.imo,
                identity_observations=identity_observations,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = len(track)
        elif args.command == "validate-observations":
            observations = []
            with args.input.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            observations.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            result = validate_observations(observations)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["summary"]["accepted_count"]
        elif args.command == "build-relationship-graph":
            observations = []
            with args.input.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            observations.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            result = build_relationship_graph(observations)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["summary"]["edge_count"]
        elif args.command == "build-vessel-history":
            observations = []
            with args.input.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            observations.append(json.loads(line))
                        except json.JSONDecodeError as exc:
                            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            result = build_vessel_history(observations)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            count = result["summary"]["accepted_observations"]
        else:
            count = ingest_csv(args.source_id, args.jurisdiction, args.url, args.output)
    except Exception as exc:
        print(f"ERROR: ingestion failed: {exc}", file=sys.stderr)
        return 1
    if args.command == "discover-sentinel1":
        print(f"Discovered {count} Sentinel-1 GRD catalogue items (metadata only) into {args.output}")
    elif args.command == "download-sentinel1":
        print(f"Downloaded {count} bytes from CDSE to {args.output}; SHA-256 {result['sha256']}")
    elif args.command == "extract-sentinel1-safe":
        print("Extracted " + str(count) + " files; SAFE manifest verified at " + result["manifest_path"] + "; report " + str(args.report))
    elif args.command == "prepare-sentinel1-snap":
        print(f"Created SNAP graph {args.graph}; not executed. Output target: {args.output_geotiff}")
    elif args.command == "run-sentinel1-snap":
        print(f"SNAP processed {count} bytes to {args.output_geotiff}; SHA-256 {result['output_sha256']}; log {args.log}")
    elif args.command == "inspect-sentinel1-raster":
        print(f"Inspected GeoTIFF metadata and bounded pixel samples ({count} bands); calibration not verified; report {args.output}")
    elif args.command == "detect-sentinel1-cfar":
        print(f"CA-CFAR produced {count} experimental bright-target clusters; not confirmed vessels; GeoJSON {args.output}")
    elif args.command == "associate-sar-candidates-ais":
        matched = sum(1 for item in result["associations"] if item["nearby_ais_reports"])
        print(f"Compared {count} SAR candidates with AIS: {matched} have nearby reports; no-match is not a dark-vessel finding; report {args.output}")
    elif args.command == "run-sentinel1-scene-pipeline":
        print(f"Completed local Sentinel-1 scene workflow; {count} experimental CFAR clusters; artifacts and pipeline report in {args.work_dir}; not confirmed vessels")
    elif args.command == "evaluate-sentinel1-cfar":
        metrics = result["summary"]
        print(f"Evaluated scene {args.scene_id}: precision {metrics['precision']:.3f}, recall {metrics['recall']:.3f}, F1 {metrics['f1']:.3f}; report {args.output}")
    elif args.command == "benchmark-sentinel1-cfar":
        metrics = result["micro_averaged"]
        print(f"Benchmarked {count} {args.split} scenes: micro precision {metrics['precision']:.3f}, recall {metrics['recall']:.3f}, F1 {metrics['f1']:.3f}; report {args.output}")
    elif args.command == "sweep-sentinel1-cfar":
        print(f"Completed {count} CFAR configurations across {result['scene_count']} {args.split} scenes; top configuration {result['best_configuration_by_micro_f1']}; report {result['report_path']}")
    elif args.command == "inspect-ossdd":
        print(f"Inspected {count} OSSDD research chips and {result['inspected_box_count']} pixel-space ship boxes; manifest {args.output}")
    elif args.command == "export-ossdd-coco":
        print(f"Exported {count} OSSDD images and {len(result['annotations'])} ship boxes to COCO JSON; pixel-space only; {args.output}")
    elif args.command == "train-ossdd-detector":
        last = result["history"][-1]
        print(f"Completed {count} training epochs; train loss {last['train_loss_mean']:.4f}, validation loss {last['validation_loss_mean']:.4f}; losses are not detection metrics; checkpoint {args.checkpoint}; report {args.output}")
    elif args.command == "infer-ossdd-detector":
        print(f"Generated {count} OSSDD pixel-space ship candidates on {result['image_count']} {result['info']['split']} chips; not georeferenced; report {args.output}")
    elif args.command == "evaluate-ossdd-detector":
        print(f"Evaluated {result['image_count']} OSSDD chips: AP@IoU {result['iou_threshold']:.2f}={result['average_precision_at_iou']:.3f}, precision={result['precision_at_score_threshold']:.3f}, recall={result['recall_at_score_threshold']:.3f}; pixel-space only; report {args.output}")
    elif args.command == "run-ossdd-cfar":
        print(f"Generated {count} pixel-space CA-CFAR candidates on {result['image_count']} OSSDD chips; output {args.output}")
    elif args.command == "compare-ossdd-cfar-model":
        print(f"Compared Faster R-CNN F1={result['model']['f1']:.3f} with CFAR F1={result['cfar']['f1']:.3f} on {count} identical {result['split']} chips; pixel-space only; report {args.output}")
    elif args.command == "compare-sentinel1-ais":
        print(f"Found {count} AIS/scene footprint-time overlap candidates; this is not SAR detection; report {args.output}")
    elif args.command == "store-ais-jsonl":
        print(
            f"Stored {result['storage']['inserted_count']} new AIS observations; "
            f"repeat deliveries {result['storage']['duplicate_delivery_count']}; "
            f"rejected {result['normalization']['rejected_count']}; database {args.database}"
        )
    elif args.command == "investigate-vessel":
        matches = result["sanctions_screening"]["exact_match_count"]
        candidates = result["sanctions_screening"]["name_candidate_count"]
        print(f"Investigated MMSI {args.mmsi}: {count} stored observations; {matches} exact sanctions identifier matches; {candidates} name-only review candidates into {args.output}")
    elif args.command == "process-ais-jsonl":
        rejected_count = result["normalization"]["summary"]["rejected_count"]
        anomaly_count = result["track_screening"]["summary"]["anomaly_count"]
        print(f"Processed {count} AIS observations; rejected {rejected_count}; flagged {anomaly_count} anomalies into {args.output}")
    elif args.command == "validate-observations":
        rejected_count = result["summary"]["rejected_count"]
        print(f"Validated {count} observations; rejected {rejected_count} into {args.output}")
    elif args.command == "build-relationship-graph":
        print(f"Built {count} source-backed relationship edges into {args.output}")
    elif args.command == "build-vessel-history":
        print(f"Processed {count} source-backed observations into {args.output}")
    else:
        print(f"Ingested {count} source records into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
