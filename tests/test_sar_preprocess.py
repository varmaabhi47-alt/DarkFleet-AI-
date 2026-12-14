"""Tests for Sentinel-1 SNAP graph generation."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from darkfleet.sar_preprocess import build_sentinel1_grd_graph, write_sentinel1_grd_graph


class Sentinel1SnapGraphTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manifest = self.root / "scene.SAFE" / "manifest.safe"
        self.manifest.parent.mkdir()
        self.manifest.write_text("<safe/>", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_expected_operator_chain_and_projection(self):
        graph = build_sentinel1_grd_graph(
            self.manifest, self.root / "out.tif", map_projection="EPSG:32631"
        )
        root = ET.fromstring(graph)
        nodes = root.findall("node")
        self.assertEqual(
            [node.findtext("operator") for node in nodes],
            ["Read", "Apply-Orbit-File", "ThermalNoiseRemoval",
             "Remove-GRD-Border-Noise", "Calibration", "Terrain-Correction", "Write"],
        )
        terrain = next(node for node in nodes if node.get("id") == "Terrain-Correction")
        params = terrain.find("parameters")
        self.assertEqual(params.findtext("mapProjection"), "${mapProjection}")
        self.assertEqual(params.findtext("pixelSpacingInMeter"), "10.0")
        self.assertEqual(params.findtext("demName"), "Copernicus 30m Global DEM")
        self.assertIsNone(params.find("saveSigma0"))
        self.assertEqual(nodes[-1].findtext("parameters/file"), "${output}")

    def test_custom_polarizations_are_applied(self):
        graph = build_sentinel1_grd_graph(
            self.manifest, self.root / "out.tif",
            map_projection="EPSG:4326", polarizations="vh", dem_name="SRTM 1Sec HGT",
        )
        root = ET.fromstring(graph)
        thermal = next(n for n in root.findall("node") if n.get("id") == "ThermalNoiseRemoval")
        self.assertEqual(thermal.findtext("parameters/selectedPolarisations"), "VH")
        terrain = next(n for n in root.findall("node") if n.get("id") == "Terrain-Correction")
        self.assertEqual(terrain.findtext("parameters/demName"), "SRTM 1Sec HGT")

    def test_rejects_missing_manifest_bad_projection_and_polarization(self):
        with self.assertRaises(ValueError):
            build_sentinel1_grd_graph(self.root / "missing", self.root / "out.tif", map_projection="EPSG:32631")
        with self.assertRaises(ValueError):
            build_sentinel1_grd_graph(self.manifest, self.root / "out.tif", map_projection="UTM")
        with self.assertRaises(ValueError):
            build_sentinel1_grd_graph(self.manifest, self.root / "out.tif", map_projection="EPSG:32631", polarizations="VV,XX")
        with self.assertRaises(ValueError):
            build_sentinel1_grd_graph(self.manifest, self.root / "out.tif", map_projection="EPSG:32631", dem_name="")

    def test_refuses_overwrite_and_writes_graph(self):
        output = self.root / "scene.tif"
        graph = self.root / "graphs" / "scene.xml"
        result = write_sentinel1_grd_graph(
            self.manifest, output, graph, map_projection="EPSG:32631"
        )
        self.assertEqual(result["status"], "graph_created_not_executed")
        self.assertTrue(graph.exists())
        with self.assertRaises(FileExistsError):
            write_sentinel1_grd_graph(
                self.manifest, output, graph, map_projection="EPSG:32631"
            )


if __name__ == "__main__":
    unittest.main()
