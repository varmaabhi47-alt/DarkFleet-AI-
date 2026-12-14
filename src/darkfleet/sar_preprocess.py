"""Generate a conservative ESA SNAP GPT graph for Sentinel-1 GRD preprocessing.

This writes a parameterized processing graph; it does not run SNAP or claim
that a scene has been processed. The user must install ESA SNAP/S1TBX and
review the selected map projection for the scene's area of interest.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

SUPPORTED_POLARIZATIONS = {"VV", "VH", "HH", "HV"}
GRAPH_ID = "DarkFleet_Sentinel1_GRD_sigma0"


def _validate_polarizations(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("polarizations must be a comma-separated list")
    parts = [part.strip().upper() for part in value.split(",")]
    if len(parts) != len(set(parts)) or any(part not in SUPPORTED_POLARIZATIONS for part in parts):
        raise ValueError("polarizations may contain unique values from VV,VH,HH,HV")
    return ",".join(parts)


def _node(parent: ET.Element, node_id: str, operator: str, source: str | None, params: dict[str, str]) -> None:
    node = ET.SubElement(parent, "node", {"id": node_id})
    ET.SubElement(node, "operator").text = operator
    sources = ET.SubElement(node, "sources")
    if source:
        ET.SubElement(sources, "sourceProduct", {"refid": source})
    parameters = ET.SubElement(
        node, "parameters",
        {"class": "com.bc.ceres.binding.dom.XppDomElement"},
    )
    for key, value in params.items():
        ET.SubElement(parameters, key).text = value


def build_sentinel1_grd_graph(
    input_manifest: str | Path,
    output_geotiff: str | Path,
    *,
    map_projection: str,
    polarizations: str = "VV,VH",
    dem_name: str = "Copernicus 30m Global DEM",
) -> str:
    """Build an ESA SNAP GPT graph for calibrated, terrain-corrected GRD data."""
    manifest = Path(input_manifest).expanduser()
    if not manifest.is_file() or manifest.name.lower() != "manifest.safe":
        raise ValueError("input must be an existing manifest.safe inside an extracted Sentinel-1 SAFE product")
    output = Path(output_geotiff).expanduser()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    if not re.fullmatch(r"EPSG:[0-9]{4,6}", map_projection or ""):
        raise ValueError("map_projection must be an explicit EPSG code such as EPSG:32631")
    selected = _validate_polarizations(polarizations)
    if not isinstance(dem_name, str) or not dem_name.strip() or len(dem_name) > 120:
        raise ValueError("dem_name must be a non-empty SNAP DEM name (maximum 120 characters)")

    root = ET.Element("graph", {"id": GRAPH_ID})
    ET.SubElement(root, "version").text = "1.0"
    _node(root, "Read", "Read", None, {
        "file": "${input}",
        "formatName": "SENTINEL-1",
    })
    _node(root, "Apply-Orbit-File", "Apply-Orbit-File", "Read", {
        "orbitType": "Sentinel Precise (Auto Download)",
        "polyDegree": "3",
        "continueOnFail": "false",
    })
    _node(root, "ThermalNoiseRemoval", "ThermalNoiseRemoval", "Apply-Orbit-File", {
        "selectedPolarisations": selected,
        "removeThermalNoise": "true",
        "reIntroduceThermalNoise": "false",
    })
    _node(root, "Remove-GRD-Border-Noise", "Remove-GRD-Border-Noise", "ThermalNoiseRemoval", {
        "selectedPolarisations": selected,
    })
    _node(root, "Calibration", "Calibration", "Remove-GRD-Border-Noise", {
        "selectedPolarisations": selected,
        "outputSigmaBand": "true",
        "outputImageScaleInDb": "false",
    })
    _node(root, "Terrain-Correction", "Terrain-Correction", "Calibration", {
        "demName": dem_name,
        "demResamplingMethod": "BILINEAR_INTERPOLATION",
        "imgResamplingMethod": "BILINEAR_INTERPOLATION",
        "pixelSpacingInMeter": "10.0",
        "mapProjection": "${mapProjection}",
        "nodataValueAtSea": "false",
    })
    _node(root, "Write", "Write", "Terrain-Correction", {
        "file": "${output}",
        "formatName": "GeoTIFF-BigTIFF",
    })
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def write_sentinel1_grd_graph(
    input_manifest: str | Path,
    output_geotiff: str | Path,
    graph_path: str | Path,
    *,
    map_projection: str,
    polarizations: str = "VV,VH",
    dem_name: str = "Copernicus 30m Global DEM",
) -> dict[str, str]:
    """Write a reusable SNAP graph without executing external software."""
    graph_file = Path(graph_path).expanduser()
    if graph_file.exists():
        raise FileExistsError(f"Refusing to overwrite existing graph: {graph_file}")
    content = build_sentinel1_grd_graph(
        input_manifest, output_geotiff,
        map_projection=map_projection, polarizations=polarizations, dem_name=dem_name,
    )
    graph_file.parent.mkdir(parents=True, exist_ok=True)
    with graph_file.open("x", encoding="utf-8") as handle:
        handle.write(content + "\n")
    return {
        "status": "graph_created_not_executed",
        "graph_path": str(graph_file),
        "input_manifest": str(Path(input_manifest).expanduser().resolve()),
        "output_geotiff": str(Path(output_geotiff).expanduser()),
        "map_projection": map_projection,
        "polarizations": _validate_polarizations(polarizations),
        "dem_name": dem_name,
        "operator_chain": "Read -> Apply-Orbit-File -> ThermalNoiseRemoval -> Remove-GRD-Border-Noise -> Calibration -> Terrain-Correction -> Write",
        "notice": "SNAP GPT has not been run. No raster has been processed and no vessel detection has been performed.",
    }
