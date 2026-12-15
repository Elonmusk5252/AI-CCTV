import json
import os
import shutil

from PIL import Image

SRC = "videos/data/yolo"
DST = "videos/data/rfdetr"
CATS = [{"id": 0, "name": "fire", "supercategory": ""},
        {"id": 1, "name": "smoke", "supercategory": ""}]


def convert(split, out_name):
    src_dir = os.path.join(SRC, "images", split)
    lbl_dir = os.path.join(SRC, "labels", split)
    out_dir = os.path.join(DST, out_name)
    os.makedirs(out_dir, exist_ok=True)
    coco = {"images": [], "annotations": [],
            "categories": CATS}
    ann_id = 1
    for f in sorted(os.listdir(src_dir)):
        img_path = os.path.join(src_dir, f)
        lbl_path = os.path.join(lbl_dir, os.path.splitext(f)[0] + ".txt")
        if not os.path.exists(lbl_path):
            continue
        with Image.open(img_path) as im:
            w, h = im.size
        iid = len(coco["images"]) + 1
        coco["images"].append({"id": iid, "width": w, "height": h, "file_name": f})
        for line in open(lbl_path):
            parts = line.split()
            if len(parts) != 5:
                continue
            cx, cy, bw, bh = (float(x) * d for x, d in zip(parts[1:], (w, h, w, h)))
            x, y = max(0.0, cx - bw / 2), max(0.0, cy - bh / 2)
            bw, bh = min(w - x, bw), min(h - y, bh)
            if bw <= 0 or bh <= 0:
                continue
            coco["annotations"].append(
                {"id": ann_id, "image_id": iid, "category_id": int(parts[0]),
                 "bbox": [x, y, bw, bh], "area": bw * bh, "iscrowd": 0})
            ann_id += 1
        shutil.copy2(img_path, os.path.join(out_dir, f))
    with open(os.path.join(out_dir, "_annotations.coco.json"), "w") as fh:
        json.dump(coco, fh)
    print(f"{out_name}: {len(coco['images'])} images, {len(coco['annotations'])} boxes")


convert("train", "train")
convert("val", "valid")
