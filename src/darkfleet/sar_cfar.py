"""Experimental CA-CFAR candidate detector for calibrated Sentinel-1 intensity GeoTIFFs."""
from __future__ import annotations
import json
import math
from pathlib import Path
from collections import deque

def _integral_image(array, np):
    return np.pad(np.cumsum(np.cumsum(array, axis=0, dtype=np.float64), axis=1, dtype=np.float64), ((1, 0), (1, 0)), mode="constant")

def _rectangle_sum(integral, radius, margin=None):
    margin = radius if margin is None else margin
    offset = margin - radius
    height = integral.shape[0] - 1 - 2 * margin
    width = integral.shape[1] - 1 - 2 * margin
    y0, x0 = offset, offset
    y1, x1 = y0 + height, x0 + width
    return (integral[y0 + 2*radius + 1:y1 + 2*radius + 1, x0 + 2*radius + 1:x1 + 2*radius + 1]
            - integral[y0:y1, x0 + 2*radius + 1:x1 + 2*radius + 1]
            - integral[y0 + 2*radius + 1:y1 + 2*radius + 1, x0:x1]
            + integral[y0:y1, x0:x1])

def _cluster_candidates(mask, values, local_mean, thresholds, min_pixels, max_candidates):
    import numpy as np
    coords=np.argwhere(mask)
    if len(coords)>max_candidates:
        raise ValueError(f"CFAR produced {len(coords)} candidate pixels, above safety limit {max_candidates}; reduce the AOI or adjust PFA after reviewing the scene.")
    visited=np.zeros(mask.shape,dtype=bool); clusters=[]; h,w=mask.shape
    for rr,cc in coords:
        row,col=int(rr),int(cc)
        if visited[row,col]: continue
        queue=deque([(row,col)]); visited[row,col]=True; pixels=[]
        while queue:
            y,x=queue.popleft(); pixels.append((y,x))
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    if not (dx or dy): continue
                    ny,nx=y+dy,x+dx
                    if 0<=ny<h and 0<=nx<w and mask[ny,nx] and not visited[ny,nx]:
                        visited[ny,nx]=True; queue.append((ny,nx))
        if len(pixels)<min_pixels: continue
        rows=np.fromiter((p[0] for p in pixels),dtype=np.int64); cols=np.fromiter((p[1] for p in pixels),dtype=np.int64)
        pixel_values=values[rows,cols]; peak=int(np.argmax(pixel_values)); py,px=int(rows[peak]),int(cols[peak])
        bg=float(local_mean[py,px])
        clusters.append({"pixel_count":len(pixels),"centroid_row":float(rows.mean()),"centroid_col":float(cols.mean()),"peak_row":py,"peak_col":px,"peak_intensity":float(pixel_values[peak]),"background_mean":bg,"cfar_threshold":float(thresholds[py,px]),"peak_to_background_ratio":float(pixel_values[peak]/max(bg,1e-30))})
    return clusters,int(len(coords))

def detect_sentinel1_cfar(input_path, output_path, *, band=1, pfa=1e-6, guard_cells=2, reference_cells=8, max_pixels=1_000_000, max_candidates=100_000, min_cluster_pixels=1, scene_id=None):
    source=Path(input_path).expanduser(); output=Path(output_path).expanduser()
    if not source.is_file(): raise FileNotFoundError(f"Input GeoTIFF does not exist: {source}")
    if output.exists(): raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    if not math.isfinite(pfa) or not 0<pfa<1: raise ValueError("PFA must be finite and strictly between 0 and 1")
    for name,value,minimum in (("band",band,1),("reference_cells",reference_cells,1),("max_pixels",max_pixels,1),("max_candidates",max_candidates,1),("min_cluster_pixels",min_cluster_pixels,1)):
        if isinstance(value,bool) or not isinstance(value,int) or value<minimum: raise ValueError(f"{name} must be an integer >= {minimum}")
    if isinstance(guard_cells,bool) or not isinstance(guard_cells,int) or guard_cells<0: raise ValueError("guard_cells must be a non-negative integer")
    try:
        import numpy as np
        import rasterio
        from rasterio.warp import transform as transform_coordinates
    except ImportError as exc:
        raise RuntimeError("CFAR requires NumPy and Rasterio; install with 'pip install -e .[sar]'") from exc
    with rasterio.open(source) as ds:
        width,height=int(ds.width),int(ds.height)
        if width*height>max_pixels: raise ValueError(f"Raster has {width*height} pixels, above configured limit {max_pixels}; crop to a smaller area of interest.")
        if band>ds.count: raise ValueError(f"Band {band} requested but raster has only {ds.count} bands")
        if ds.crs is None: raise ValueError("Raster has no CRS; refusing to emit unreferenced candidate locations")
        radius=guard_cells+reference_cells
        if width<=2*radius or height<=2*radius: raise ValueError("Raster is too small for configured CFAR window")
        data=ds.read(band,out_dtype="float64")
        if data.shape!=(height,width): raise ValueError("Raster band shape does not match declared dimensions")
        nodata=ds.nodatavals[band-1]; valid=np.isfinite(data)&(data>0)
        if nodata is not None and math.isfinite(float(nodata)): valid &= data!=float(nodata)
        valid_count=int(valid.sum())
        if not valid_count: raise ValueError("Selected band contains no finite positive intensity pixels")
        values=np.where(valid,data,0.0)
        del data
        outer_integral=_integral_image(values,np)
        outer_sum=_rectangle_sum(outer_integral,radius,margin=radius)
        inner_sum=_rectangle_sum(outer_integral,guard_cells,margin=radius)
        ring_sum=outer_sum-inner_sum
        np.maximum(ring_sum,0.0,out=ring_sum)
        del outer_integral,outer_sum,inner_sum
        valid_float=valid.astype(np.float64)
        count_integral=_integral_image(valid_float,np)
        outer_count=_rectangle_sum(count_integral,radius,margin=radius)
        inner_count=_rectangle_sum(count_integral,guard_cells,margin=radius)
        ring_count=outer_count-inner_count
        del count_integral,valid_float,outer_count,inner_count
        nominal=(2*radius+1)**2-(2*guard_cells+1)**2
        min_refs=max(1,int(math.ceil(nominal*0.5)))
        local_mean=np.divide(ring_sum,ring_count,out=np.zeros_like(ring_sum),where=ring_count>=min_refs)
        safe=np.maximum(ring_count,1.0)
        thresholds=safe*(np.power(pfa,-1.0/safe)-1.0)*local_mean
        margin=radius
        centers=values[margin:-margin,margin:-margin]
        mask=valid[margin:-margin,margin:-margin]&(ring_count>=min_refs)&(centers>thresholds)
        clusters,candidate_count=_cluster_candidates(mask,centers,local_mean,thresholds,min_cluster_pixels,max_candidates)
        affine,crs=ds.transform,ds.crs
    features=[]
    for i,cluster in enumerate(clusters,1):
        row=cluster["centroid_row"]+margin; col=cluster["centroid_col"]+margin
        x,y=rasterio.transform.xy(affine,row,col,offset="center")
        lon,lat=transform_coordinates(crs,"EPSG:4326",[float(x)],[float(y)])
        px,py=cluster["peak_col"]+margin,cluster["peak_row"]+margin
        peak_x,peak_y=rasterio.transform.xy(affine,py,px,offset="center")
        peak_lon,peak_lat=transform_coordinates(crs,"EPSG:4326",[float(peak_x)],[float(peak_y)])
        props={"candidate_id":i,"pixel_count":cluster["pixel_count"],"peak_intensity_linear":cluster["peak_intensity"],"local_background_mean_linear":cluster["background_mean"],"cfar_threshold_linear":cluster["cfar_threshold"],"peak_to_background_ratio":cluster["peak_to_background_ratio"],"centroid_pixel":{"row":row,"column":col},"peak_pixel":{"row":py,"column":px},"peak_coordinate_wgs84":[float(peak_lon[0]),float(peak_lat[0])],"human_review_required":True,"not_a_confirmed_vessel":True}
        features.append({"type":"Feature","geometry":{"type":"Point","coordinates":[float(lon[0]),float(lat[0])]},"properties":props})
    report={"type":"FeatureCollection","features":features,"darkfleet_metadata":{"detector":"CA-CFAR","scene_id":scene_id,"input_path":str(source.resolve()),"input_band":band,"input_dimensions":{"width":width,"height":height},"false_alarm_probability_parameter":pfa,"guard_cells":guard_cells,"reference_cells":reference_cells,"nominal_reference_cell_count":nominal,"minimum_valid_reference_cells":min_refs,"valid_input_pixels":valid_count,"candidate_pixel_count":candidate_count,"cluster_count":len(features),"status":"experimental_image_candidates_only","assumption":"Locally homogeneous exponential intensity clutter; real SAR clutter may violate this assumption.","notice":"Experimental CA-CFAR output only. Bright candidates may be land, waves, infrastructure, sidelobes or noise. No vessel identity, AIS-dark status, sanctions status or wrongdoing is established. Validate on labelled, scene-separated SAR data before operational use."}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x",encoding="utf-8") as handle: json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False); handle.write("\n")
    return {"output":str(output.resolve()),"candidate_pixel_count":candidate_count,"cluster_count":len(features),"valid_input_pixels":valid_count,"status":report["darkfleet_metadata"]["status"]}
