"""Fair pixel-space comparison of Faster R-CNN and CA-CFAR on identical OSSDD chips."""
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

def _score_candidates(candidates,truth,tolerance):
    ranked=sorted(candidates,key=lambda x:x["score"],reverse=True)
    matched=set(); tp=fp=0
    for candidate in ranked:
        best=None; best_distance=float("inf")
        for index,target in enumerate(truth):
            if index in matched: continue
            distance=math.hypot(candidate["x"]-target["x"],candidate["y"]-target["y"])
            if distance<best_distance: best_distance=distance; best=index
        if best is not None and best_distance<=tolerance: matched.add(best); tp+=1
        else: fp+=1
    fn=len(truth)-tp
    precision=tp/(tp+fp) if tp+fp else (1.0 if fn==0 else 0.0)
    recall=tp/len(truth) if truth else (1.0 if not ranked else 0.0)
    f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
    return {"candidate_count":len(candidates),"true_positive":tp,"false_positive":fp,
            "false_negative":fn,"precision":precision,"recall":recall,"f1":f1,
            "false_candidates_per_chip":fp}

def compare_ossdd_cfar_and_model(annotations_path,model_predictions_path,cfar_manifest_path,output_path,*,
        distance_tolerance_pixels=10.0,model_score_threshold=0.5,max_cfar_candidates_per_chip=300):
    """Compare both methods on exactly the same validation or test OSSDD chips."""
    if not math.isfinite(distance_tolerance_pixels) or distance_tolerance_pixels<=0:
        raise ValueError("distance_tolerance_pixels must be finite and positive")
    if not math.isfinite(model_score_threshold) or not 0<=model_score_threshold<=1:
        raise ValueError("model_score_threshold must be in [0,1]")
    if isinstance(max_cfar_candidates_per_chip,bool) or not isinstance(max_cfar_candidates_per_chip,int) or not 1<=max_cfar_candidates_per_chip<=10000:
        raise ValueError("max_cfar_candidates_per_chip must be between 1 and 10000")
    annotations=_read_json(annotations_path,"OSSDD annotations")
    model=_read_json(model_predictions_path,"Faster R-CNN predictions")
    manifest_path=Path(cfar_manifest_path).expanduser().resolve()
    manifest=_read_json(manifest_path,"CFAR manifest")
    split=(annotations.get("darkfleet_validation") or {}).get("split")
    if split not in ("val","test"): raise ValueError("Comparison is allowed only on val or test annotations")
    if (model.get("info") or {}).get("split")!=split or manifest.get("split")!=split:
        raise ValueError("Annotations, model predictions and CFAR manifest must use the same val/test split")
    images,anns=annotations.get("images"),annotations.get("annotations")
    if not isinstance(images,list) or not isinstance(anns,list): raise ValueError("OSSDD annotations require images and annotations arrays")
    image_ids={x.get("id") for x in images}
    if len(image_ids)!=len(images) or None in image_ids: raise ValueError("OSSDD image IDs must be unique and present")
    truth={i:[] for i in image_ids}
    for ann in anns:
        box=ann.get("bbox")
        if ann.get("image_id") not in image_ids or not isinstance(box,list) or len(box)!=4: raise ValueError("Invalid ground-truth annotation")
        x,y,w,h=box
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in box) or w<=0 or h<=0: raise ValueError("Invalid ground-truth box coordinates")
        truth[ann["image_id"]].append({"x":x+w/2,"y":y+h/2})
    model_by_id={i:[] for i in image_ids}
    for pred in model.get("predictions",[]):
        if pred.get("image_id") not in image_ids: raise ValueError("Model prediction references unknown image")
        box,score=pred.get("bbox"),pred.get("score")
        if not isinstance(box,list) or len(box)!=4: raise ValueError("Model prediction requires a bbox")
        x,y,w,h=box; _validate_point(x,y,score,"Model prediction")
        if w<=0 or h<=0 or score>1: raise ValueError("Invalid model prediction box or score")
        if score>=model_score_threshold: model_by_id[pred["image_id"]].append({"x":x+w/2,"y":y+h/2,"score":score})
    entries=manifest.get("chips")
    if not isinstance(entries,list): raise ValueError("CFAR manifest requires a chips array")
    cfar_by_id={i:[] for i in image_ids}; seen=set()
    for entry in entries:
        image_id=entry.get("image_id")
        if image_id not in image_ids or image_id in seen: raise ValueError("CFAR manifest has unknown or duplicate image_id")
        seen.add(image_id)
        candidate_path=(manifest_path.parent/entry.get("geojson","")).resolve()
        if manifest_path.parent.resolve() not in candidate_path.parents: raise ValueError("CFAR GeoJSON path escapes the manifest directory")
        doc=_read_json(candidate_path,"CFAR GeoJSON")
        if doc.get("type")!="FeatureCollection" or (doc.get("darkfleet_metadata") or {}).get("detector")!="CA-CFAR":
            raise ValueError("Each CFAR file must be a DarkFleet CA-CFAR FeatureCollection")
        candidates=[]
        for feature in doc.get("features",[]):
            props=feature.get("properties") or {}; pixel=props.get("centroid_pixel")
            if not isinstance(pixel,dict): raise ValueError("CFAR feature lacks centroid_pixel coordinates")
            row,col=pixel.get("row"),pixel.get("column"); score=props.get("peak_to_background_ratio")
            _validate_point(col,row,score,"CFAR candidate")
            candidates.append({"x":float(col),"y":float(row),"score":float(score)})
        cfar_by_id[image_id]=sorted(candidates,key=lambda x:x["score"],reverse=True)[:max_cfar_candidates_per_chip]
    if seen!=image_ids: raise ValueError(f"CFAR manifest must include exactly one file per chip; missing {len(image_ids-seen)}")
    per_chip=[]; totals={"model":[],"cfar":[]}
    for image in images:
        iid=image["id"]; targets=truth[iid]
        mr=_score_candidates(model_by_id[iid],targets,distance_tolerance_pixels)
        cr=_score_candidates(cfar_by_id[iid],targets,distance_tolerance_pixels)
        per_chip.append({"image_id":iid,"file_name":image.get("file_name"),"ground_truth_count":len(targets),"model":mr,"cfar":cr})
        totals["model"].append(mr); totals["cfar"].append(cr)
    def aggregate(rows):
        tp=sum(x["true_positive"] for x in rows); fp=sum(x["false_positive"] for x in rows); fn=sum(x["false_negative"] for x in rows)
        precision=tp/(tp+fp) if tp+fp else (1.0 if fn==0 else 0.0)
        recall=tp/(tp+fn) if tp+fn else (1.0 if fp==0 else 0.0)
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
        return {"candidate_count":sum(x["candidate_count"] for x in rows),"true_positive":tp,"false_positive":fp,
                "false_negative":fn,"precision":precision,"recall":recall,"f1":f1,
                "false_candidates_per_chip":fp/len(rows) if rows else 0.0}
    result={"status":"comparison_complete","split":split,"image_count":len(images),
        "ground_truth_ship_count":sum(len(x) for x in truth.values()),"distance_tolerance_pixels":distance_tolerance_pixels,
        "model_score_threshold":model_score_threshold,"max_cfar_candidates_per_chip":max_cfar_candidates_per_chip,
        "model":aggregate(totals["model"]),"cfar":aggregate(totals["cfar"]),"per_chip":per_chip,
        "method":"Both methods converted to candidate centre points and scored on identical chips with the same one-to-one Euclidean pixel-distance matching. CFAR rank uses peak-to-background ratio, not a probability.",
        "caution":"OSSDD chip metrics only. They do not establish global performance, geographic localisation, vessel identity or dark-vessel status. Keep validation and test acquisitions independent; do not tune against the final test split."}
    output=Path(output_path)
    if output.exists(): raise FileExistsError(f"Refusing to overwrite comparison report: {output}")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result
