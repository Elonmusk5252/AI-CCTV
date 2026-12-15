import os
import random
import shutil

SRC = "videos/data"
IMG, LBL = os.path.join(SRC, "images"), os.path.join(SRC, "labels")

imgs = {}
for f in os.listdir(IMG):
    if f.lower().endswith(".jpg"):
        imgs.setdefault(f[:-4].replace(" ", "_"), f)

pairs, skipped, dup = [], 0, 0
seen_stems = set()
for f in sorted(os.listdir(LBL)):
    if not f.endswith(".txt"):
        continue
    stem = f[:-4]
    if "-" in stem:
        stem = stem.split("-", 1)[1]
    if stem not in imgs:
        skipped += 1
        print(f"skip (no image): {f}")
        continue
    if stem in seen_stems:
        dup += 1
        print(f"skip (duplicate match): {f}")
        continue
    seen_stems.add(stem)
    pairs.append((stem + ".jpg", stem + ".txt"))

for stem_jpg, _ in pairs:
    stem = stem_jpg[:-4]
    src, dst = os.path.join(IMG, imgs[stem]), os.path.join(IMG, stem_jpg)
    if src != dst:
        os.rename(src, dst)
    src, dst = os.path.join(LBL, stem + ".txt"), os.path.join(LBL, stem + ".txt")
    if src != dst:
        os.rename(src, dst)

unlabeled = len(imgs) - len(pairs)
print(f"matched+renamed: {len(pairs)}, skipped labels: {skipped}, unlabeled images: {unlabeled}")

random.seed(42)
random.shuffle(pairs)
n_val = max(1, int(len(pairs) * 0.2))
splits = {"val": pairs[:n_val], "train": pairs[n_val:]}

for split, files in splits.items():
    di = os.path.join(SRC, "yolo", "images", split)
    dl = os.path.join(SRC, "yolo", "labels", split)
    os.makedirs(di, exist_ok=True)
    os.makedirs(dl, exist_ok=True)
    for i, l in files:
        shutil.copy2(os.path.join(IMG, i), os.path.join(di, i))
        shutil.copy2(os.path.join(LBL, l), os.path.join(dl, l))

with open(os.path.join(SRC, "data.yaml"), "w") as fh:
    fh.write(
        f"path: {os.path.abspath(os.path.join(SRC, 'yolo')).replace(chr(92), '/')}\n"
        "train: images/train\nval: images/val\nnames:\n  0: fire\n  1: smoke\n"
    )
print(f"dataset: {len(splits['train'])} train / {len(splits['val'])} val -> {SRC}/yolo")
