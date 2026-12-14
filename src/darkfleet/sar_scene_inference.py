"""Tiled inference over a georeferenced Sentinel-1 intensity GeoTIFF.

Research-only bridge from the OSSDD chip model to full scenes. Requires a trained
VV or VH checkpoint and a raster whose polarization and calibration are verified
by the operator. It does not preprocess SAFE products or infer missing metadata.
"""
from __future__ import annotations
import json, math
from pathlib import Path


def infer_sentinel1_scene(input_raster, checkpoint_path, output_path, *,
                          tile_size=512, overlap=64, batch_size=2,
                          score_floor=0.05, nms_iou=0.3, device="auto", polarization=None,
                          max_tiles=20000):
    try:
        import numpy as np
        import rasterio
        import torch
        from rasterio.windows import Window
        from rasterio.warp import transform as reproject
        from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn
        from torchvision.ops import nms
    except ImportError as exc:
        raise RuntimeError("Install optional dependencies: pip install -e '.[sar-ml]'") from exc
    source=Path(input_raster).expanduser().resolve()
    checkpoint_file=Path(checkpoint_path).expanduser().resolve()
    output=Path(output_path).expanduser()
    if not source.is_file() or not checkpoint_file.is_file():
        raise FileNotFoundError("Input GeoTIFF and checkpoint must both exist")
    if output.exists(): raise FileExistsError(f"Refusing to overwrite: {output}")
    for name,value,minimum in (("tile_size",tile_size,128),("batch_size",batch_size,1),("max_tiles",max_tiles,1)):
        if isinstance(value,bool) or not isinstance(value,int) or value<minimum: raise ValueError(f"{name} must be an integer >= {minimum}")
    if isinstance(overlap,bool) or not isinstance(overlap,int) or overlap<0 or overlap>=tile_size//2:
        raise ValueError("overlap must be an integer from 0 to less than half tile_size")
    if not math.isfinite(score_floor) or not 0<=score_floor<=1: raise ValueError("score_floor must be in [0,1]")
    if not math.isfinite(nms_iou) or not 0<nms_iou<=1: raise ValueError("nms_iou must be in (0,1]")
    selected=("cuda" if torch.cuda.is_available() else "cpu") if device=="auto" else device
    if selected not in ("cpu","cuda") or (selected=="cuda" and not torch.cuda.is_available()):
        raise ValueError("device must be auto/cpu/cuda and requested accelerator must exist")
    ckpt=torch.load(checkpoint_file,map_location=selected,weights_only=True)
    if ckpt.get("model")!="fasterrcnn_mobilenet_v3_large_fpn" or ckpt.get("num_classes")!=2 or ckpt.get("checkpoint_schema_version") not in ("1.0","1.1"):
        raise ValueError("Unsupported DarkFleet checkpoint schema/model")
    pol=(ckpt.get("dataset") or {}).get("train_polarization")
    if pol not in ("VV","VH"): raise ValueError("Checkpoint must declare VV or VH training polarization")
    if polarization not in ("VV","VH") or polarization != pol: raise ValueError("Explicit input --polarization must match checkpoint polarization")
    expected="per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels"
    if ckpt.get("normalization")!=expected: raise ValueError("Checkpoint normalization is incompatible")
    model=fasterrcnn_mobilenet_v3_large_fpn(weights=None,weights_backbone=None,num_classes=2,min_size=512,max_size=700)
    model.load_state_dict(ckpt["state_dict"]); model.roi_heads.detections_per_img=300
    model.to(selected).eval()
    with rasterio.open(source) as ds:
        if ds.crs is None or ds.transform.is_identity: raise ValueError("Scene requires a valid CRS and affine transform")
        if ds.count!=1: raise ValueError("Expected a single-band polarization GeoTIFF; select/export one band explicitly")
        if ds.width<tile_size or ds.height<tile_size: raise ValueError("Scene is smaller than tile_size; use a smaller tile_size")
        width,height=ds.width,ds.height
        step=tile_size-overlap
        windows=[]
        for top in range(0,height,step):
            for left in range(0,width,step):
                w=min(tile_size,width-left); h=min(tile_size,height-top)
                if w<tile_size or h<tile_size:
                    left=max(0,width-tile_size); top=max(0,height-tile_size); w=h=tile_size
                win=Window(left,top,w,h)
                if not any(x.col_off==win.col_off and x.row_off==win.row_off for x in windows): windows.append(win)
        if len(windows)>max_tiles: raise ValueError(f"Scene requires {len(windows)} tiles, above max_tiles={max_tiles}; crop area of interest")
        candidates=[]
        for start in range(0,len(windows),batch_size):
            batch_windows=windows[start:start+batch_size]; tensors=[]; arrays=[]
            for win in batch_windows:
                masked=ds.read(1,window=win,masked=True).astype("float32")
                raw=np.asarray(masked.data,dtype=np.float32)
                valid=(~np.ma.getmaskarray(masked)) & np.isfinite(raw)
                vals=raw[valid]
                if not vals.size: arrays.append(None); tensors.append(None); continue
                lo,hi=np.percentile(vals,[1,99])
                if not np.isfinite(lo) or hi<=lo: hi=lo+1.0
                scaled=np.zeros(raw.shape,dtype=np.float32)
                scaled[valid]=np.clip((raw[valid]-lo)/(hi-lo),0,1)
                arrays.append(valid)
                tensors.append(torch.from_numpy(scaled.copy()).unsqueeze(0).repeat(3,1,1))
            valid_pairs=[(i,t) for i,t in enumerate(tensors) if t is not None]
            if not valid_pairs: continue
            with torch.no_grad(): outputs=model([t.to(selected) for _,t in valid_pairs])
            for (local_i,_),pred in zip(valid_pairs,outputs):
                win=batch_windows[local_i]
                for box,score in zip(pred["boxes"].detach().cpu().tolist(),pred["scores"].detach().cpu().tolist()):
                    if score<score_floor: continue
                    x1,y1,x2,y2=box
                    x1=max(0,min(float(win.width),x1)); x2=max(0,min(float(win.width),x2))
                    y1=max(0,min(float(win.height),y1)); y2=max(0,min(float(win.height),y2))
                    if x2<=x1 or y2<=y1: continue
                    gx1,gy1=x1+win.col_off,y1+win.row_off
                    gx2,gy2=x2+win.col_off,y2+win.row_off
                    candidates.append({"box":[gx1,gy1,gx2,gy2],"score":float(score)})
        affine,crs=ds.transform,ds.crs
        dimensions={"width":width,"height":height}
    if not candidates: kept=[]
    else:
        boxes=torch.tensor([c["box"] for c in candidates],dtype=torch.float32)
        scores=torch.tensor([c["score"] for c in candidates],dtype=torch.float32)
        chosen=nms(boxes,scores,nms_iou).tolist()
        kept=[candidates[i] for i in chosen]
    features=[]
    for idx,c in enumerate(kept,1):
        x1,y1,x2,y2=c["box"]; col=(x1+x2)/2; row=(y1+y2)/2
        px,py=rasterio.transform.xy(affine,row,col,offset="ul")
        lon,lat=reproject(crs,"EPSG:4326",[px],[py])
        features.append({"type":"Feature","geometry":{"type":"Point","coordinates":[float(lon[0]),float(lat[0])]},
          "properties":{"candidate_id":idx,"score":c["score"],"bbox_pixel_xyxy":c["box"],
          "human_review_required":True,"not_a_vessel_identification":True}})
    result={"type":"FeatureCollection","features":features,"darkfleet_metadata":{
      "detector":"DarkFleet-OSSDD-FasterRCNN","checkpoint":str(checkpoint_file),
      "checkpoint_polarization":pol,"input_raster":str(source),"input_polarization_operator_declared":polarization,
      "dimensions":dimensions,"tile_size":tile_size,"overlap":overlap,"tile_count":len(windows),
      "raw_candidate_count":len(candidates),"nms_candidate_count":len(features),"nms_iou":nms_iou,
      "score_floor":score_floor,"device":selected,"crs":str(crs),"coordinate_reference_system":"EPSG:4326",
      "status":"experimental_full_scene_candidates_only",
      "limitations":["Input must already be radiometrically calibrated and terrain-corrected by a verified preprocessing workflow.",
      "Input polarization is operator-declared; this tool cannot verify it from generic GeoTIFF metadata.",
      "OSSDD chip-to-scene domain shift is unvalidated; these scores are not calibrated probabilities.",
      "No independent full-scene accuracy claim is made.","Candidate points are box centers, not precise vessel positions."]}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x",encoding="utf-8") as handle: json.dump(result,handle,ensure_ascii=False,indent=2,allow_nan=False); handle.write("\n")
    return result
