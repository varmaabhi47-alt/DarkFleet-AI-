"""Pixel-space CA-CFAR baseline and fair comparison with Faster R-CNN on OSSDD."""
from __future__ import annotations
import json, math
from pathlib import Path

def _read_json(path,label):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc: raise ValueError(f"Cannot read {label}: {exc}") from exc

def _validate_point(x,y,score,label):
    if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (x,y,score)):
        raise ValueError(f"{label} coordinates and score must be finite numbers")
    if score<0: raise ValueError(f"{label} score must be non-negative")

def run_ossdd_cfar_baseline(dataset_root,annotations_path,output_path,*,band=1,pfa=1e-6,
        guard_cells=2,reference_cells=8,max_pixels=1_000_000,max_candidates=100_000,
        min_cluster_pixels=1,max_detections_per_chip=300):
    """Run the same CA-CFAR math in chip pixel space; no CRS is required."""
    if not math.isfinite(pfa) or not 0<pfa<1: raise ValueError("pfa must be in (0,1)")
    for name,value,minimum in (("band",band,1),("reference_cells",reference_cells,1),
        ("max_pixels",max_pixels,1),("max_candidates",max_candidates,1),
        ("min_cluster_pixels",min_cluster_pixels,1),("max_detections_per_chip",max_detections_per_chip,1)):
        if isinstance(value,bool) or not isinstance(value,int) or value<minimum: raise ValueError(f"{name} must be an integer >= {minimum}")
    if isinstance(guard_cells,bool) or not isinstance(guard_cells,int) or guard_cells<0: raise ValueError("guard_cells must be a non-negative integer")
    doc=_read_json(annotations_path,"OSSDD COCO annotations")
    split=(doc.get("darkfleet_validation") or {}).get("split")
    if split not in ("val","test"): raise ValueError("CA-CFAR baseline is allowed only on val or test manifests")
    root=Path(dataset_root).expanduser().resolve()
    try:
        import numpy as np
        import rasterio
        from darkfleet.sar_cfar import _integral_image,_rectangle_sum,_cluster_candidates
    except ImportError as exc: raise RuntimeError("Install optional SAR dependencies with pip install -e '.[sar]'") from exc
    predictions=[]; per_chip=[]
    radius=guard_cells+reference_cells
    nominal=(2*radius+1)**2-(2*guard_cells+1)**2
    min_refs=max(1,int(math.ceil(nominal*0.5)))
    for info in doc.get("images",[]):
        image_path=(root/info["file_name"]).resolve()
        if root not in image_path.parents or not image_path.is_file(): raise ValueError(f"Missing or unsafe OSSDD image path: {image_path}")
        with rasterio.open(image_path) as ds:
            if band>ds.count: raise ValueError(f"Band {band} unavailable in {image_path}")
            height,width=int(ds.height),int(ds.width)
            if width*height>max_pixels: raise ValueError(f"Chip {info['file_name']} exceeds max_pixels={max_pixels}")
            if width<=2*radius or height<=2*radius: raise ValueError(f"Chip too small for CFAR window: {info['file_name']}")
            if width!=info["width"] or height!=info["height"]: raise ValueError(f"COCO/raster dimensions disagree for {image_path}")
            data=ds.read(band,out_dtype="float64")
            nodata=ds.nodatavals[band-1]
        valid=np.isfinite(data)&(data>0)
        if nodata is not None and math.isfinite(float(nodata)): valid &= data!=float(nodata)
        valid_count=int(valid.sum())
        if not valid_count: raise ValueError(f"No positive finite intensity pixels in {image_path}")
        values=np.where(valid,data,0.0)
        del data
        outer=_integral_image(values,np); outer_sum=_rectangle_sum(outer,radius,margin=radius)
        inner_sum=_rectangle_sum(outer,guard_cells,margin=radius); ring_sum=outer_sum-inner_sum
        np.maximum(ring_sum,0.0,out=ring_sum); del outer,outer_sum,inner_sum
        valid_float=valid.astype(np.float64); count_integral=_integral_image(valid_float,np)
        outer_count=_rectangle_sum(count_integral,radius,margin=radius)
        inner_count=_rectangle_sum(count_integral,guard_cells,margin=radius)
        ring_count=outer_count-inner_count; del valid_float,count_integral,outer_count,inner_count
        local_mean=np.divide(ring_sum,ring_count,out=np.zeros_like(ring_sum),where=ring_count>=min_refs)
        safe=np.maximum(ring_count,1.0)
        thresholds=safe*(np.power(pfa,-1.0/safe)-1.0)*local_mean
        centers=values[radius:-radius,radius:-radius]
        mask=valid[radius:-radius,radius:-radius]&(ring_count>=min_refs)&(centers>thresholds)
        clusters,candidate_pixels=_cluster_candidates(mask,centers,local_mean,thresholds,min_cluster_pixels,max_candidates)
        chip_predictions=[]
        for cluster in clusters:
            row=cluster["centroid_row"]+radius; col=cluster["centroid_col"]+radius
            chip_predictions.append({"image_id":info["id"],"file_name":info["file_name"],
                "x":float(col),"y":float(row),"score":float(cluster["peak_to_background_ratio"]),
                "score_semantics":"peak_to_background_ratio_not_probability","category_id":1})
        chip_predictions=sorted(chip_predictions,key=lambda x:x["score"],reverse=True)[:max_detections_per_chip]
        predictions.extend(chip_predictions)
        per_chip.append({"image_id":info["id"],"valid_pixels":valid_count,
            "candidate_pixels":candidate_pixels,"candidate_clusters":len(clusters),
            "retained_candidates":len(chip_predictions)})
    result={"info":{"detector":"CA-CFAR","split":split,"coordinate_system":"top-left-origin image pixels",
        "not_georeferenced":True,"band":band,"pfa":pfa,"guard_cells":guard_cells,
        "reference_cells":reference_cells,"max_detections_per_chip":max_detections_per_chip,
        "score_semantics":"peak-to-background ratio used only for ranking; not probability",
        "method":"Same CA-CFAR integral-image algorithm as scene detector; chip coordinates only."},
        "predictions":predictions,"image_count":len(per_chip),"per_chip":per_chip,
        "caution":"Experimental baseline only. Bright pixel clusters can be clutter, land, waves or noise. No vessel identity or dark-vessel finding is established."}
    output=Path(output_path)
    if output.exists(): raise FileExistsError(f"Refusing to overwrite CFAR baseline: {output}")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result

def _score_candidates(candidates,truth,tolerance):
    ranked=sorted(candidates,key=lambda x:x["score"],reverse=True); matched=set(); tp=fp=0
    for candidate in ranked:
        best=None; best_distance=float("inf")
        for index,target in enumerate(truth):
            if index in matched: continue
            distance=math.hypot(candidate["x"]-target["x"],candidate["y"]-target["y"])
            if distance<best_distance: best_distance=distance; best=index
        if best is not None and best_distance<=tolerance: matched.add(best); tp+=1
        else: fp+=1
    fn=len(truth)-tp; precision=tp/(tp+fp) if tp+fp else (1.0 if fn==0 else 0.0)
    recall=tp/len(truth) if truth else (1.0 if not ranked else 0.0)
    f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
    return {"candidate_count":len(candidates),"true_positive":tp,"false_positive":fp,
        "false_negative":fn,"precision":precision,"recall":recall,"f1":f1}

def compare_ossdd_cfar_and_model(annotations_path,model_predictions_path,cfar_predictions_path,output_path,*,
        distance_tolerance_pixels=10.0,model_score_threshold=0.5,max_cfar_candidates_per_chip=300):
    """Compare both methods on exactly the same validation or test OSSDD chips."""
    if not math.isfinite(distance_tolerance_pixels) or distance_tolerance_pixels<=0: raise ValueError("distance_tolerance_pixels must be finite and positive")
    if not math.isfinite(model_score_threshold) or not 0<=model_score_threshold<=1: raise ValueError("model_score_threshold must be in [0,1]")
    if isinstance(max_cfar_candidates_per_chip,bool) or not isinstance(max_cfar_candidates_per_chip,int) or not 1<=max_cfar_candidates_per_chip<=10000: raise ValueError("max_cfar_candidates_per_chip must be between 1 and 10000")
    annotations=_read_json(annotations_path,"OSSDD annotations"); model=_read_json(model_predictions_path,"Faster R-CNN predictions")
    cfar=_read_json(cfar_predictions_path,"CA-CFAR predictions")
    split=(annotations.get("darkfleet_validation") or {}).get("split")
    if split not in ("val","test"): raise ValueError("Comparison is allowed only on val or test annotations")
    if (model.get("info") or {}).get("split")!=split or (cfar.get("info") or {}).get("split")!=split:
        raise ValueError("Annotations, model predictions and CFAR predictions must use the same val/test split")
    images,anns=annotations.get("images"),annotations.get("annotations")
    if not isinstance(images,list) or not isinstance(anns,list): raise ValueError("OSSDD annotations require images and annotations arrays")
    ids={x.get("id") for x in images}
    if len(ids)!=len(images) or None in ids: raise ValueError("OSSDD image IDs must be unique and present")
    truth={i:[] for i in ids}
    for ann in anns:
        box=ann.get("bbox")
        if ann.get("image_id") not in ids or not isinstance(box,list) or len(box)!=4: raise ValueError("Invalid ground-truth annotation")
        x,y,w,h=box
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in box) or w<=0 or h<=0: raise ValueError("Invalid ground-truth box coordinates")
        truth[ann["image_id"]].append({"x":x+w/2,"y":y+h/2})
    model_by={i:[] for i in ids}; cfar_by={i:[] for i in ids}
    for pred in model.get("predictions",[]):
        if pred.get("image_id") not in ids: raise ValueError("Model prediction references unknown image")
        box,score=pred.get("bbox"),pred.get("score")
        if not isinstance(box,list) or len(box)!=4: raise ValueError("Model prediction requires a bbox")
        x,y,w,h=box; _validate_point(x,y,score,"Model prediction")
        if w<=0 or h<=0 or score>1: raise ValueError("Invalid model prediction box or score")
        if score>=model_score_threshold: model_by[pred["image_id"]].append({"x":x+w/2,"y":y+h/2,"score":score})
    for pred in cfar.get("predictions",[]):
        iid,x,y,score=pred.get("image_id"),pred.get("x"),pred.get("y"),pred.get("score")
        if iid not in ids: raise ValueError("CFAR prediction references unknown image")
        _validate_point(x,y,score,"CFAR prediction")
        cfar_by[iid].append({"x":float(x),"y":float(y),"score":float(score)})
    for iid in ids: cfar_by[iid]=sorted(cfar_by[iid],key=lambda x:x["score"],reverse=True)[:max_cfar_candidates_per_chip]
    per_chip=[]; methods={"model":[],"cfar":[]}
    for image in images:
        iid=image["id"]; target=truth[iid]
        mr=_score_candidates(model_by[iid],target,distance_tolerance_pixels)
        cr=_score_candidates(cfar_by[iid],target,distance_tolerance_pixels)
        per_chip.append({"image_id":iid,"file_name":image.get("file_name"),"ground_truth_count":len(target),"model":mr,"cfar":cr})
        methods["model"].append(mr); methods["cfar"].append(cr)
    def aggregate(rows):
        tp=sum(x["true_positive"] for x in rows); fp=sum(x["false_positive"] for x in rows); fn=sum(x["false_negative"] for x in rows)
        precision=tp/(tp+fp) if tp+fp else (1.0 if fn==0 else 0.0)
        recall=tp/(tp+fn) if tp+fn else (1.0 if fp==0 else 0.0)
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
        return {"candidate_count":sum(x["candidate_count"] for x in rows),"true_positive":tp,
            "false_positive":fp,"false_negative":fn,"precision":precision,"recall":recall,"f1":f1,
            "false_candidates_per_chip":fp/len(rows) if rows else 0.0}
    result={"status":"comparison_complete","split":split,"image_count":len(images),
        "ground_truth_ship_count":sum(len(x) for x in truth.values()),
        "distance_tolerance_pixels":distance_tolerance_pixels,"model_score_threshold":model_score_threshold,
        "max_cfar_candidates_per_chip":max_cfar_candidates_per_chip,
        "model":aggregate(methods["model"]),"cfar":aggregate(methods["cfar"]),"per_chip":per_chip,
        "method":"Both methods converted to candidate centre points and scored on identical chips with the same one-to-one Euclidean pixel-distance matching. CFAR score is peak-to-background ratio, not a probability.",
        "caution":"OSSDD chip metrics only. They do not establish global performance, geographic localisation, vessel identity or dark-vessel status. Keep validation and test acquisitions independent; do not tune against the final test split."}
    output=Path(output_path)
    if output.exists(): raise FileExistsError(f"Refusing to overwrite comparison report: {output}")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result
