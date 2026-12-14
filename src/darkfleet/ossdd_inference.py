"""OSSDD Faster R-CNN inference and pixel-space evaluation."""
from __future__ import annotations
import json, math
from pathlib import Path


def _read_coco(path):
    try:
        doc=json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read COCO file: {exc}") from exc
    if not isinstance(doc,dict) or not isinstance(doc.get("images"),list) or not isinstance(doc.get("annotations"),list):
        raise ValueError("COCO document requires images and annotations arrays")
    if (doc.get("darkfleet_validation") or {}).get("not_georeferenced") is not True:
        raise ValueError("Expected DarkFleet OSSDD pixel-coordinate COCO export")
    ids=set()
    for image in doc["images"]:
        if not isinstance(image,dict) or not isinstance(image.get("id"),int) or image["id"] in ids:
            raise ValueError("Invalid or duplicate COCO image id")
        ids.add(image["id"])
        name=image.get("file_name")
        if not isinstance(name,str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("Unsafe COCO image path")
    for ann in doc["annotations"]:
        if not isinstance(ann,dict): raise ValueError("Invalid COCO annotation")
        box=ann.get("bbox")
        if ann.get("image_id") not in ids or not isinstance(box,list) or len(box)!=4:
            raise ValueError("Invalid COCO annotation")
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in box) or box[2]<=0 or box[3]<=0:
            raise ValueError("Invalid COCO bounding box")
    return doc



def _validate_checkpoint_metadata(checkpoint, coco_doc):
    """Reject checkpoints with missing schema or mismatched SAR preprocessing."""
    if checkpoint.get("model") != "fasterrcnn_mobilenet_v3_large_fpn" or checkpoint.get("num_classes") != 2:
        raise ValueError("Unsupported or incompatible DarkFleet checkpoint")
    if checkpoint.get("checkpoint_schema_version") not in ("1.0", "1.1"):
        raise ValueError("Checkpoint is missing the supported DarkFleet metadata schema")
    manifest_polarization=(coco_doc.get("darkfleet_validation") or {}).get("polarization")
    checkpoint_polarization=(checkpoint.get("dataset") or {}).get("train_polarization")
    if manifest_polarization not in ("VV","VH") or checkpoint_polarization not in ("VV","VH"):
        raise ValueError("Inference requires explicit VV/VH polarization metadata in both checkpoint and COCO manifest")
    if manifest_polarization != checkpoint_polarization:
        raise ValueError(f"Polarization mismatch: checkpoint={checkpoint_polarization}, inference_manifest={manifest_polarization}")
    expected="per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels"
    if checkpoint.get("normalization") != expected:
        raise ValueError("Checkpoint preprocessing metadata is incompatible with this inference implementation")


def run_ossdd_inference(dataset_root,coco_path,checkpoint_path,output_path,*,batch_size=2,device="auto",score_floor=0.001,max_detections=300):
    if isinstance(batch_size,bool) or not isinstance(batch_size,int) or not 1<=batch_size<=16:
        raise ValueError("batch_size must be between 1 and 16")
    if isinstance(max_detections,bool) or not isinstance(max_detections,int) or not 1<=max_detections<=1000:
        raise ValueError("max_detections must be between 1 and 1000")
    if not math.isfinite(score_floor) or not 0<=score_floor<=1: raise ValueError("score_floor must be in [0,1]")
    output=Path(output_path)
    if output.exists(): raise ValueError("Output exists; choose a new path")
    doc=_read_coco(coco_path)
    split=(doc.get("darkfleet_validation") or {}).get("split")
    if split not in ("val","test"): raise ValueError("Inference is allowed only on val or test manifests, not training data")
    root=Path(dataset_root).expanduser().resolve()
    for image in doc["images"]:
        if not (root/image["file_name"]).is_file(): raise ValueError(f"Missing image: {root/image['file_name']}")
    try:
        import numpy as np
        import rasterio
        import torch
        from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn
    except ImportError as exc: raise RuntimeError("Install optional ML dependencies with: pip install -e '.[sar-ml]'") from exc
    if device=="auto": selected="cuda" if torch.cuda.is_available() else "cpu"
    elif device in ("cpu","cuda"):
        if device=="cuda" and not torch.cuda.is_available(): raise ValueError("CUDA requested but unavailable")
        selected=device
    else: raise ValueError("device must be auto, cpu, or cuda")
    checkpoint=torch.load(checkpoint_path,map_location=selected,weights_only=True)
    _validate_checkpoint_metadata(checkpoint, doc)
    model=fasterrcnn_mobilenet_v3_large_fpn(weights=None,weights_backbone=None,num_classes=2,min_size=512,max_size=700)
    model.load_state_dict(checkpoint["state_dict"])
    model.roi_heads.detections_per_img = max_detections
    model.to(selected); model.eval()
    predictions=[]
    for start in range(0,len(doc["images"]),batch_size):
        batch_infos=doc["images"][start:start+batch_size]; tensors=[]
        for info in batch_infos:
            path=(root/info["file_name"]).resolve()
            if root not in path.parents: raise ValueError("Image path escapes dataset root")
            with rasterio.open(path) as raster:
                if raster.count!=1 or raster.width!=info["width"] or raster.height!=info["height"] or raster.dtypes[0]!="float32":
                    raise ValueError(f"Unexpected raster shape/band/dtype: {path}")
                masked=raster.read(1,masked=True)
            raw=np.asarray(masked.data,dtype=np.float32)
            valid_mask=(~np.ma.getmaskarray(masked)) & np.isfinite(raw)
            valid=raw[valid_mask]
            if not valid.size: raise ValueError(f"No finite, unmasked pixels: {path}")
            lo,hi=np.percentile(valid,[1,99])
            if not np.isfinite(lo) or not np.isfinite(hi) or hi<=lo: hi=lo+1.0
            scaled=np.zeros(raw.shape,dtype=np.float32)
            scaled[valid_mask]=np.clip((raw[valid_mask]-lo)/(hi-lo),0,1)
            tensors.append(torch.from_numpy(scaled.copy()).unsqueeze(0).repeat(3,1,1))
        with torch.no_grad():
            outputs=model([tensor.to(selected) for tensor in tensors])
        for info,pred in zip(batch_infos,outputs):
            boxes=pred["boxes"].detach().cpu().tolist()
            scores=pred["scores"].detach().cpu().tolist()
            for box,score in zip(boxes,scores):
                if score<score_floor: continue
                x1,y1,x2,y2=box
                x1=max(0.0,min(float(info["width"]),x1)); x2=max(0.0,min(float(info["width"]),x2))
                y1=max(0.0,min(float(info["height"]),y1)); y2=max(0.0,min(float(info["height"]),y2))
                if x2<=x1 or y2<=y1: continue
                predictions.append({"image_id":info["id"],"file_name":info["file_name"],
                    "bbox":[x1,y1,x2-x1,y2-y1],"score":float(score),"category_id":1})
    result={"info":{"model":checkpoint["model"],"polarization":checkpoint.get("polarization"),
        "checkpoint":str(checkpoint_path),"split":split,"coordinate_system":"top-left-origin image pixels",
        "not_georeferenced":True,"score_floor":score_floor,"max_detections_per_image":max_detections,
        "normalization":checkpoint.get("normalization"),
        "checkpoint_schema_version":checkpoint.get("checkpoint_schema_version"),
        "checkpoint_seed":checkpoint.get("seed"),
        "checkpoint_dataset":checkpoint.get("dataset"),
        "reproducibility":checkpoint.get("reproducibility")},
        "predictions":predictions,"image_count":len(doc["images"]),
        "interpretation":"Candidate boxes only. Pixel coordinates are not geographic positions and detections are not proof of vessel identity or wrongdoing."}
    # Keep the strongest bounded number per image, retaining scores for AP ranking.
    bounded=[]
    for info in doc["images"]:
        candidates=[p for p in predictions if p["image_id"]==info["id"]]
        bounded.extend(sorted(candidates,key=lambda x:x["score"],reverse=True)[:max_detections])
    result["predictions"]=bounded
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result


def _iou(a,b):
    ax,ay,aw,ah=a; bx,by,bw,bh=b
    x1=max(ax,bx); y1=max(ay,by); x2=min(ax+aw,bx+bw); y2=min(ay+ah,by+bh)
    inter=max(0.0,x2-x1)*max(0.0,y2-y1)
    union=aw*ah+bw*bh-inter
    return inter/union if union>0 else 0.0


def evaluate_ossdd_predictions(predictions_path,annotations_path,*,score_threshold=0.5,iou_threshold=0.5):
    pred_doc=_read_coco(annotations_path)
    try: pred=json.loads(Path(predictions_path).read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc: raise ValueError(f"Cannot read prediction JSON: {exc}") from exc
    if not isinstance(pred,dict) or not isinstance(pred.get("predictions"),list) or not isinstance(pred.get("info"),dict):
        raise ValueError("Prediction file must be a DarkFleet inference report")
    split=(pred_doc.get("darkfleet_validation") or {}).get("split")
    if split not in ("val","test") or pred["info"].get("split")!=split:
        raise ValueError("Prediction and annotation split labels must match and be val or test")
    if not math.isfinite(score_threshold) or not 0<=score_threshold<=1: raise ValueError("score_threshold must be in [0,1]")
    if not math.isfinite(iou_threshold) or not 0<iou_threshold<=1: raise ValueError("iou_threshold must be in (0,1]")
    image_ids={x["id"] for x in pred_doc["images"]}
    gt={i:[] for i in image_ids}
    for ann in pred_doc["annotations"]: gt[ann["image_id"]].append(ann["bbox"])
    detections=pred["predictions"]; seen=set()
    for item in detections:
        if not isinstance(item,dict) or item.get("image_id") not in image_ids: raise ValueError("Prediction references unknown image")
        box=item.get("bbox"); score=item.get("score")
        if not isinstance(box,list) or len(box)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in box) or box[2]<=0 or box[3]<=0:
            raise ValueError("Invalid predicted bbox")
        if not isinstance(score,(int,float)) or not math.isfinite(score) or not 0<=score<=1: raise ValueError("Invalid prediction score")
    ranked=sorted(detections,key=lambda x:x["score"],reverse=True)
    matched={i:set() for i in image_ids}; tp_flags=[]; fp_flags=[]
    for item in ranked:
        best=None; best_iou=0.0
        for idx,box in enumerate(gt[item["image_id"]]):
            if idx in matched[item["image_id"]]: continue
            value=_iou(item["bbox"],box)
            if value>best_iou: best_iou=value; best=idx
        if best is not None and best_iou>=iou_threshold:
            matched[item["image_id"]].add(best); tp_flags.append(1); fp_flags.append(0)
        else: tp_flags.append(0); fp_flags.append(1)
    total_gt=sum(len(x) for x in gt.values())
    cumulative_tp=[]; cumulative_fp=[]; a=b=0
    for t,f in zip(tp_flags,fp_flags):
        a+=t; b+=f; cumulative_tp.append(a); cumulative_fp.append(b)
    recalls=[v/total_gt if total_gt else 0.0 for v in cumulative_tp]
    precisions=[t/(t+f) for t,f in zip(cumulative_tp,cumulative_fp)]
    envelope=precisions[:]
    for i in range(len(envelope)-2,-1,-1): envelope[i]=max(envelope[i],envelope[i+1])
    ap=0.0
    if total_gt:
        for level in [i/100 for i in range(101)]:
            eligible=[envelope[i] for i,r in enumerate(recalls) if r>=level]
            ap+=max(eligible) if eligible else 0.0
        ap/=101
    kept=[p for p in detections if p["score"]>=score_threshold]
    threshold_matches={i:set() for i in image_ids}; tp=0
    for p in sorted(kept,key=lambda x:x["score"],reverse=True):
        candidates=[(_iou(p["bbox"],box),idx) for idx,box in enumerate(gt[p["image_id"]]) if idx not in threshold_matches[p["image_id"]]]
        if candidates:
            value,idx=max(candidates)
            if value>=iou_threshold: threshold_matches[p["image_id"]].add(idx); tp+=1
    fp=len(kept)-tp; fn=total_gt-tp
    precision=tp/(tp+fp) if tp+fp else (1.0 if fn==0 else 0.0)
    recall=tp/total_gt if total_gt else (1.0 if not kept else 0.0)
    f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
    return {"status":"evaluation_complete","split":split,"image_count":len(image_ids),"ground_truth_boxes":total_gt,
        "prediction_count":len(detections),"iou_threshold":iou_threshold,"score_threshold":score_threshold,
        "average_precision_at_iou":ap,"precision_at_score_threshold":precision,"recall_at_score_threshold":recall,
        "f1_at_score_threshold":f1,"true_positive":tp,"false_positive":fp,"false_negative":fn,
        "coordinate_system":"pixel coordinates","not_georeferenced":True,
        "method":"101-point interpolated AP at the specified IoU; greedy score-ordered one-to-one matching per image",
        "caution":"Metrics apply only to these supplied OSSDD chips and annotations. They do not establish global vessel detection performance or dark-vessel identification."}
