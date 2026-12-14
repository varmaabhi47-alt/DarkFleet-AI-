"""Tests for experimental Sentinel-1 CA-CFAR baseline."""
import json, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from darkfleet.sar_cfar import detect_sentinel1_cfar

class FakeTransform:
    def xy(self, transform, row, col, offset="center"): return float(col)+0.5,float(row)+0.5
class FakeDataset:
    def __init__(self,array,crs="EPSG:32631"): self.array=array; self.height,self.width=array.shape; self.count=1; self.crs=crs; self.nodatavals=(None,); self.transform="fake"
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self,band,out_dtype=None): return self.array.astype(out_dtype)
class CfarTests(unittest.TestCase):
    def modules(self,array,crs="EPSG:32631"):
        ds=FakeDataset(array,crs); rio=types.ModuleType("rasterio"); rio.open=lambda p:ds; rio.transform=FakeTransform()
        warp=types.ModuleType("rasterio.warp"); warp.transform=lambda src,dst,x,y:(x,y); rio.warp=warp
        return {"rasterio":rio,"rasterio.warp":warp}
    def test_detects_bright_pixel_and_writes_geojson(self):
        rng=np.random.default_rng(7); image=rng.exponential(1.0,size=(80,80)); image[40,40]=100.0
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"scene.tif"; out=Path(d)/"candidates.geojson"; src.write_bytes(b"fixture")
            with patch.dict(sys.modules,self.modules(image)):
                result=detect_sentinel1_cfar(src,out,pfa=1e-4,guard_cells=1,reference_cells=4)
            report=json.loads(out.read_text())
        self.assertGreaterEqual(result["cluster_count"],1); self.assertEqual(report["type"],"FeatureCollection")
        self.assertTrue(all(f["properties"]["not_a_confirmed_vessel"] for f in report["features"]))
    def test_pixel_cap_and_missing_crs(self):
        image=np.ones((50,50))
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"s.tif"; src.write_bytes(b"x")
            with patch.dict(sys.modules,self.modules(image)):
                with self.assertRaisesRegex(ValueError,"above configured limit"): detect_sentinel1_cfar(src,Path(d)/"o",max_pixels=100)
            with patch.dict(sys.modules,self.modules(image,None)):
                with self.assertRaisesRegex(ValueError,"no CRS"): detect_sentinel1_cfar(src,Path(d)/"o")
    def test_invalid_pfa_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"s.tif"; out=Path(d)/"o"; src.write_bytes(b"x")
            with self.assertRaisesRegex(ValueError,"PFA"): detect_sentinel1_cfar(src,out,pfa=1.0)
            out.write_text("existing")
            with self.assertRaises(FileExistsError): detect_sentinel1_cfar(src,out)
if __name__=="__main__": unittest.main()
