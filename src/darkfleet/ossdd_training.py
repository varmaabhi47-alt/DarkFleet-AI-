"""Research-only Faster R-CNN baseline for OSSDD single-band SAR chips."""
from __future__ import annotations
import hashlib, json, math, random
from pathlib import Path


def validate_training_inputs(dataset_root, train_json, val_json, *, max_images=500):
    root=Path(dataset_root).expanduser().resolve()
    train_path=Path(train_json).expanduser().resolve()
    val_path=Path(val_json).expanduser().resolve()
    if train_path == val_path:
        raise ValueError("Train and validation COCO files must be different")
    if isinstance(max_images,bool) or not isinstance(max_images,int) or not 1 <= max_images <= 100000:
        raise ValueError("max_images must be between 1 and 100000")
    try:
        train=json.loads(train_path.read_text(encoding="utf-8"))
        val=json.loads(val_path.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read train/validation COCO JSON: {exc}") from exc
    sets={}
    for label,doc,expected in (("train",train,"train"),("validation",val,"val")):
        if not isinstance(doc,dict) or not isinstance(doc.get("images"),list) or not isinstance(doc.get("annotations"),list):
            raise ValueError(f"{label} COCO document requires images and annotations arrays")
        if (doc.get("darkfleet_validation") or {}).get("split") != expected:
            raise ValueError(f"{label} manifest must declare split={expected!r}")
        if not doc["images"] or len(doc["images"]) > max_images:
            raise ValueError(f"{label} image count must be between 1 and --max-images={max_images}")
        ids=set(); names=set()
        for image in doc["images"]:
            if not isinstance(image,dict) or not isinstance(image.get("id"),int) or image["id"] in ids:
                raise ValueError(f"Invalid or duplicate image id in {label} manifest")
            ids.add(image["id"])
            name=image.get("file_name")
            if not isinstance(name,str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"Unsafe or missing image file_name in {label} manifest")
            if name in names:
                raise ValueError(f"Duplicate image path in {label} manifest: {name}")
            names.add(name)
            if not (root/name).is_file():
                raise ValueError(f"Missing {label} image file: {root/name}")
        for ann in doc["annotations"]:
            if not isinstance(ann,dict) or ann.get("image_id") not in ids:
                raise ValueError(f"Annotation in {label} manifest references an unknown image")
            box=ann.get("bbox")
            if not isinstance(box,list) or len(box)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in box) or box[2]<=0 or box[3]<=0:
                raise ValueError(f"Invalid COCO bbox in {label} manifest")
        sets[label]=names
    overlap=sets["train"] & sets["validation"]
    if overlap:
        raise ValueError(f"Train/validation leakage: {len(overlap)} image paths appear in both manifests")
    return {"dataset_root":str(root),"train_manifest":str(train_path),"validation_manifest":str(val_path),
            "train_image_count":len(sets["train"]),"validation_image_count":len(sets["validation"]),
            "train_annotation_count":len(train["annotations"]),"validation_annotation_count":len(val["annotations"]),
            "disjoint_image_paths":True,"official_split_labels_checked":True,"max_images_per_split":max_images}


def train_ossdd_detector(dataset_root, train_json, val_json, checkpoint_path, report_path, *,
                         epochs=3,batch_size=2,max_images=500,learning_rate=0.0005,seed=42,device="auto"):
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2**32-1")
    if isinstance(epochs,bool) or not isinstance(epochs,int) or not 1<=epochs<=100: raise ValueError("epochs must be between 1 and 100")
    if isinstance(batch_size,bool) or not isinstance(batch_size,int) or not 1<=batch_size<=16: raise ValueError("batch_size must be between 1 and 16")
    if not math.isfinite(learning_rate) or not 0<learning_rate<=0.1: raise ValueError("learning_rate must be in (0, 0.1]")
    checkpoint=Path(checkpoint_path).expanduser(); report=Path(report_path).expanduser()
    if checkpoint.exists() or report.exists(): raise ValueError("Checkpoint or report already exists; choose new output paths")
    validated=validate_training_inputs(dataset_root,train_json,val_json,max_images=max_images)
    try:
        import numpy as np
        import rasterio
        import torch
        from torch.utils.data import Dataset,DataLoader
        from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn
    except ImportError as exc:
        raise RuntimeError("Install optional ML dependencies with: pip install -e '.[sar-ml]'") from exc
    if device=="auto": selected="cuda" if torch.cuda.is_available() else "cpu"
    elif device in ("cpu","cuda"):
        if device=="cuda" and not torch.cuda.is_available(): raise ValueError("CUDA requested but unavailable")
        selected=device
    else: raise ValueError("device must be auto, cpu, or cuda")
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if torch.cuda.is_available(): torch.cuda.manual_seed_all(seed)
    # Improve repeatability without promising bit-for-bit identity across hardware
    # or library versions. Some CUDA kernels remain nondeterministic.
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    root=Path(dataset_root).expanduser().resolve()
    class ChipDataset(Dataset):
        def __init__(self,path):
            doc=json.loads(Path(path).read_text(encoding="utf-8")); self.images=doc["images"]
            self.anns={x["id"]:[] for x in self.images}
            for ann in doc["annotations"]: self.anns[ann["image_id"]].append(ann)
        def __len__(self): return len(self.images)
        def __getitem__(self,index):
            info=self.images[index]; path=(root/info["file_name"]).resolve()
            if root not in path.parents: raise ValueError("Image path escapes dataset root")
            with rasterio.open(path) as src:
                if src.count!=1 or src.width!=info["width"] or src.height!=info["height"] or src.dtypes[0]!="float32":
                    raise ValueError(f"Unexpected SAR raster shape/band/dtype: {path}")
                masked=src.read(1,masked=True)
            raw=np.asarray(masked.data,dtype=np.float32)
            valid_mask=(~np.ma.getmaskarray(masked)) & np.isfinite(raw)
            valid=raw[valid_mask]
            if not valid.size: raise ValueError(f"No finite, unmasked pixels: {path}")
            lo,hi=np.percentile(valid,[1,99])
            if not np.isfinite(lo) or not np.isfinite(hi) or hi<=lo: hi=lo+1.0
            scaled=np.zeros(raw.shape,dtype=np.float32)
            scaled[valid_mask]=np.clip((raw[valid_mask]-lo)/(hi-lo),0,1)
            image=torch.from_numpy(scaled.copy()).unsqueeze(0).repeat(3,1,1)
            boxes=[]
            for ann in self.anns[info["id"]]:
                x,y,w,h=ann["bbox"]; boxes.append([x,y,x+w,y+h])
            target={"boxes":torch.as_tensor(boxes,dtype=torch.float32).reshape(-1,4),
                    "labels":torch.ones((len(boxes),),dtype=torch.int64),
                    "image_id":torch.tensor([info["id"]]),
                    "area":torch.as_tensor([b[2]*b[3] for b in boxes],dtype=torch.float32),
                    "iscrowd":torch.zeros((len(boxes),),dtype=torch.int64)}
            return image,target
    def collate(batch): return tuple(zip(*batch))
    train_ds=ChipDataset(train_json); val_ds=ChipDataset(val_json)
    gen=torch.Generator().manual_seed(seed)
    train_loader=DataLoader(train_ds,batch_size=batch_size,shuffle=True,num_workers=0,collate_fn=collate,generator=gen)
    val_loader=DataLoader(val_ds,batch_size=batch_size,shuffle=False,num_workers=0,collate_fn=collate)
    model=fasterrcnn_mobilenet_v3_large_fpn(weights=None,weights_backbone=None,num_classes=2,min_size=512,max_size=700).to(selected)
    optimizer=torch.optim.SGD([p for p in model.parameters() if p.requires_grad],lr=learning_rate,momentum=0.9,weight_decay=0.0005)
    history=[]
    for epoch in range(1,epochs+1):
        model.train(); train_losses=[]
        for images,targets in train_loader:
            images=[x.to(selected) for x in images]; targets=[{k:v.to(selected) for k,v in t.items()} for t in targets]
            losses=model(images,targets); total=sum(losses.values())
            if not torch.isfinite(total): raise RuntimeError(f"Non-finite training loss at epoch {epoch}")
            optimizer.zero_grad(set_to_none=True); total.backward(); optimizer.step(); train_losses.append(float(total.detach().cpu()))
        model.train(); val_losses=[]
        # Detection models need training mode to return loss dictionaries. Freeze
        # BatchNorm/Dropout during validation so validation chips do not mutate
        # running statistics or inject stochastic dropout into the next epoch.
        for module in model.modules():
            if isinstance(module, (torch.nn.modules.batchnorm._BatchNorm, torch.nn.modules.dropout._DropoutNd)):
                module.eval()
        with torch.no_grad():
            for images,targets in val_loader:
                images=[x.to(selected) for x in images]; targets=[{k:v.to(selected) for k,v in t.items()} for t in targets]
                total=sum(model(images,targets).values())
                if not torch.isfinite(total): raise RuntimeError(f"Non-finite validation loss at epoch {epoch}")
                val_losses.append(float(total.detach().cpu()))
        history.append({"epoch":epoch,"train_loss_mean":sum(train_losses)/len(train_losses),
                        "validation_loss_mean":sum(val_losses)/len(val_losses),
                        "train_batches":len(train_losses),"validation_batches":len(val_losses)})
    checkpoint.parent.mkdir(parents=True,exist_ok=True); report.parent.mkdir(parents=True,exist_ok=True)
    def file_sha256(path):
        digest=hashlib.sha256()
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024*1024), b""): digest.update(chunk)
        return digest.hexdigest()
    train_doc=json.loads(Path(train_json).read_text(encoding="utf-8"))
    val_doc=json.loads(Path(val_json).read_text(encoding="utf-8"))
    metadata={"checkpoint_schema_version":"1.0",
              "model":"fasterrcnn_mobilenet_v3_large_fpn","num_classes":2,"class_names":["background","ship"],
              "polarization":json.loads(Path(train_json).read_text(encoding="utf-8"))["info"].get("polarization"),
              "normalization":"per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels",
              "seed":seed,
              "reproducibility":{"python_numpy_torch_seeds_set":True,"cudnn_deterministic":True,
                  "cudnn_benchmark":False,"bitwise_reproducibility_guaranteed":False},
              "dataset":{"name":"OSSDD","repository":"https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset",
                  "license":"CC-BY-NC-SA-4.0 for annotations/metadata/code; Sentinel imagery terms separate",
                  "train_manifest_sha256":file_sha256(train_json),"validation_manifest_sha256":file_sha256(val_json),
                  "train_polarization":train_doc.get("darkfleet_validation",{}).get("polarization"),
                  "validation_polarization":val_doc.get("darkfleet_validation",{}).get("polarization")},
              "training":{"epochs":epochs,"batch_size":batch_size,"learning_rate":learning_rate,
              "device":selected,"max_images_per_split":max_images},"data_validation":validated,"history":history,
              "scope":"non-commercial research prototype; losses are not detection accuracy metrics"}
    torch.save({"state_dict":model.state_dict(),**metadata},checkpoint)
    result={"status":"training_complete",**metadata,"checkpoint":str(checkpoint),
            "interpretation":{"validation_loss_is_not_AP":True,"no_precision_recall_or_accuracy_claim":True,
                              "test_split_not_used":True}}
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result
