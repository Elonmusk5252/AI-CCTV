import datetime
import glob
import json
import os
import random
import shutil
import sys
import threading
import time
from pathlib import Path

import cv2
import torch
import yaml

# ====================== CONFIG ======================
KAGGLE_DATASET_SLUG = "roscoekerby/firesmoke-detection-yolo-v9"
HF_CANDIDATES = ['jojomoi-meme/fog_fire_detection']

WORK_DIR = Path('/kaggle/working/dataset')
CLEAN_DIR = Path('/kaggle/working/fire_smoke_clean')
PREPARED = Path('/kaggle/working/prepared_dataset')
OUT = '/kaggle/working/output'
os.makedirs(OUT, exist_ok=True)

MAX_IMAGES = 8000     # None = use everything
EPOCHS = 40
BATCH_SIZE = 4
GRAD_ACCUM = 4
RESOLUTION = 560      # must be divisible by 56 for RF-DETR Base
USE_ALL_GPUS = True   # False -> single GPU
# ====================================================

class_names = {0: 'fire', 1: 'smoke'}


# ---------- dataset locate ----------
def yolo_roots(root):
    roots = []
    for images_dir in root.rglob('images'):
        if images_dir.is_dir() and (images_dir.parent / 'labels').is_dir():
            roots.append(images_dir.parent)
    return roots


def find_added_inputs():
    inp = Path('/kaggle/input')
    if not inp.exists():
        return []
    roots = []
    for item in inp.iterdir():
        roots.extend(yolo_roots(item))
    return roots


def copy_into(roots, target):
    if target.exists():
        shutil.rmtree(target)
    (target / 'images').mkdir(parents=True)
    (target / 'labels').mkdir(parents=True)
    total = 0
    for root in roots:
        for img in (root / 'images').rglob('*'):
            if img.is_file() and img.suffix.lower() in ('.png', '.jpg', '.jpeg'):
                label = Path(str(img).replace('images', 'labels')).with_suffix('.txt')
                if label.exists():
                    shutil.copy(img, target / 'images' / img.name)
                    shutil.copy(label, target / 'labels' / label.name)
                    total += 1
        for meta in ('data.yaml', 'data.yml', 'classes.txt'):
            p = root / meta
            if p.exists() and not (target / meta).exists():
                shutil.copy(p, target / meta)
    return total


def locate():
    roots = find_added_inputs()
    if roots:
        print('Using dataset added via "Add input"')
        return roots
    try:
        import kagglehub
        dl = Path(kagglehub.dataset_download(KAGGLE_DATASET_SLUG))
        roots = yolo_roots(dl)
        if roots:
            print('Downloaded via kagglehub:', dl)
            return roots
    except Exception as exc:
        print('kagglehub failed:', exc)
    try:
        from huggingface_hub import snapshot_download
        for ds in HF_CANDIDATES:
            dl = Path(snapshot_download(ds, repo_type='dataset'))
            roots = yolo_roots(dl)
            if roots:
                print('Downloaded via Hugging Face:', dl)
                return roots
    except Exception as exc:
        print('HF failed:', exc)
    sys.exit('No dataset found. Add your dataset as a Kaggle input, or enable Internet.')


# ---------- class remap ----------
def load_class_names(root):
    for cand in (root / 'data.yaml', root / 'data.yml'):
        if cand.exists():
            try:
                data = yaml.safe_load(cand.read_text())
                names = data.get('names')
                if isinstance(names, list):
                    return {i: str(n) for i, n in enumerate(names)}
                if isinstance(names, dict):
                    return {int(k): str(v) for k, v in names.items()}
            except Exception as exc:
                print('Could not read', cand, exc)
    classes_files = sorted(root.rglob('classes.txt'))
    if classes_files:
        names = [l.strip() for l in classes_files[0].read_text().splitlines() if l.strip()]
        return {i: n for i, n in enumerate(names)}
    return None


def to_hazard_id(name):
    key = (name or '').strip().lower()
    if key in ('fire', 'flame', 'flames', 'fires', 'fire_flame',
               'fire/smoke', 'smoke/fire', 'smokes/fire', 'fire and smoke'):
        return 0
    if key in ('smoke', 'smokes'):
        return 1
    return None


# ---------- clean + split ----------
def make_pairs(id_map):
    if CLEAN_DIR.exists():
        shutil.rmtree(CLEAN_DIR)
    (CLEAN_DIR / 'images').mkdir(parents=True)
    (CLEAN_DIR / 'labels').mkdir(parents=True)

    image_files = [d for d in (WORK_DIR / 'images').rglob('*')
                   if d.is_file() and d.suffix.lower() in ('.png', '.jpg', '.jpeg')]

    pairs, boxes = [], 0
    for img in sorted(image_files):
        label = Path(str(img).replace('images', 'labels')).with_suffix('.txt')
        if not label.exists():
            continue
        new_lines = []
        for line in label.read_text().splitlines():
            parts = line.split()
            if len(parts) != 5:
                continue
            hid = id_map.get(int(parts[0]))
            if hid is None:
                continue
            new_lines.append(f'{hid} ' + ' '.join(parts[1:]))
        if not new_lines:
            continue
        shutil.copy(img, CLEAN_DIR / 'images' / img.name)
        (CLEAN_DIR / 'labels' / f'{img.stem}.txt').write_text('\n'.join(new_lines))
        pairs.append((str(CLEAN_DIR / 'images' / img.name),
                      str(CLEAN_DIR / 'labels' / f'{img.stem}.txt')))
        boxes += len(new_lines)
    return pairs, boxes


# ---------- COCO ----------
def parse_yolo(label_path, width, height, counter):
    anns = []
    try:
        with open(label_path) as handle:
            lines = handle.readlines()
    except FileNotFoundError:
        return [], counter
    for line in lines:
        parts = line.strip().split()
        if len(parts) != 5:
            continue
        cid = int(parts[0])
        cx, cy, wn, hn = map(float, parts[1:])
        x = max(0.0, cx * width - wn * width / 2)
        y = max(0.0, cy * height - hn * height / 2)
        w = min(width - x, wn * width)
        h = min(height - y, hn * height)
        if w <= 0 or h <= 0:
            continue
        counter += 1
        anns.append({'id': counter, 'image_id': None, 'category_id': cid,
                     'bbox': [x, y, w, h], 'area': w * h, 'iscrowd': 0})
    return anns, counter


def create_split(pairs, out_dir, id_offset):
    out_dir.mkdir(parents=True, exist_ok=True)
    coco = {
        'info': {'description': 'CCTV Fire/Smoke Dataset (COCO)', 'version': '1.0',
                 'year': 2026, 'date_created': datetime.datetime.now(datetime.UTC).isoformat(' ')},
        'licenses': [], 'images': [], 'annotations': [],
        'categories': [{'id': cid, 'name': name, 'supercategory': ''}
                       for cid, name in class_names.items()],
    }
    counter = 0
    for image_path, label_path in pairs:
        image = cv2.imread(image_path)
        if image is None:
            continue
        height, width, _ = image.shape
        iid = len(coco['images']) + id_offset
        coco['images'].append({'id': iid, 'width': width, 'height': height,
                               'file_name': Path(image_path).name})
        anns, counter = parse_yolo(label_path, width, height, counter)
        for a in anns:
            a['image_id'] = iid
        coco['annotations'].extend(anns)
        shutil.copy(image_path, out_dir / Path(image_path).name)
    with open(out_dir / '_annotations.coco.json', 'w') as handle:
        json.dump(coco, handle, indent=2)
    print(f'{out_dir.name}: {len(coco["images"])} images, {len(coco["annotations"])} annotations')


# ====================== MAIN ======================
if __name__ == '__main__':
    roots = locate()
    n_imgs = copy_into(roots, WORK_DIR)
    print('images copied:', n_imgs)
    print('labels:', len(list((WORK_DIR / 'labels').glob('*.txt'))))

    names_map = load_class_names(WORK_DIR)
    print('Dataset classes (id -> name):', names_map)

    id_map, skipped = {}, {}
    if names_map:
        for cid, name in names_map.items():
            hid = to_hazard_id(name)
            if hid is not None:
                id_map[cid] = hid
            else:
                skipped[cid] = name
    else:
        id_map = {0: 0, 1: 1}
        print('No data.yaml/classes.txt found - assuming class 0 = fire, class 1 = smoke.')

    if not id_map:
        sys.exit('No fire/smoke classes found. Add a data.yaml/classes.txt to the dataset.')

    print('Class remap (source -> fire/smoke):', id_map)
    print('Skipped classes (not fire/smoke):', skipped or 'none')

    pairs, boxes = make_pairs(id_map)
    print(f'{len(pairs)} usable image/annotation pairs')
    print(f'{boxes} total fire/smoke boxes')

    random.Random(42).shuffle(pairs)
    if MAX_IMAGES and len(pairs) > MAX_IMAGES:
        pairs = pairs[:MAX_IMAGES]
        print(f'Capped to {MAX_IMAGES} images (MAX_IMAGES={MAX_IMAGES}).')

    train_ratio, valid_ratio = 0.7, 0.2
    n = len(pairs)
    nt = int(n * train_ratio)
    nv = int(n * valid_ratio)
    splits = {'train': pairs[:nt], 'valid': pairs[nt:nt + nv], 'test': pairs[nt + nv:]}
    for key, value in splits.items():
        print(key, len(value))
    if not splits['train'] or not splits['valid']:
        sys.exit('Not enough labelled fire/smoke images for a train/valid split.')

    if PREPARED.exists():
        shutil.rmtree(PREPARED)
    offset = 0
    for name, data in splits.items():
        create_split(data, PREPARED / name, offset)
        offset += len(data)
    print('COCO dataset ready at', PREPARED)

    # ---- resume: auto-detect a Lightning checkpoint added as an input ----
    # resume -> trainer.fit(ckpt_path=...) which REQUIRES a full Lightning
    # .ckpt (weights + optimizer/scheduler state). Weights-only .pth files
    # cannot continue training, so only .ckpt files are considered here.
    RESUME = None
    candidates = []
    candidates += glob.glob('/kaggle/working/fire_smoke_last.ckpt')
    candidates += glob.glob('/kaggle/input/**/fire_smoke_last.ckpt', recursive=True)
    candidates += glob.glob('/kaggle/working/last.ckpt')
    candidates += glob.glob('/kaggle/input/**/last.ckpt', recursive=True)
    candidates += glob.glob('/kaggle/working/*.ckpt')
    candidates += glob.glob('/kaggle/input/**/*.ckpt', recursive=True)
    candidates = [c for c in candidates if os.path.getsize(c) > 1_000_000]
    if candidates:
        candidates.sort(key=os.path.getmtime, reverse=True)
        RESUME = candidates[0]
    print('Resume:', RESUME or 'fresh start')
    if RESUME is None:
        pth_cands = glob.glob('/kaggle/input/**/fire_smoke_checkpoint*.pth', recursive=True)
        if pth_cands:
            print('WARNING: only weights-only .pth checkpoints were found; those CANNOT '
                  'resume Lightning training. Upload fire_smoke_last.ckpt (or '
                  'output/last.ckpt) as a Kaggle input to continue where the last run '
                  'stopped. Without it, training starts fresh.')

    # ---- backup thread: copy every new checkpoint to /kaggle/working ----
    last = {}

    def backup_loop():
        while True:
            try:
                files = (glob.glob(os.path.join(OUT, 'checkpoint*.pth'))
                         + glob.glob(os.path.join(OUT, '*.ckpt')))
                for p in files:
                    name = os.path.basename(p)
                    sig = (os.path.getmtime(p), os.path.getsize(p))
                    if last.get(name) != sig:
                        shutil.copy(p, '/kaggle/working/fire_smoke_' + name)
                        last[name] = sig
                        print(f'[{time.ctime()}] backed up {name} ({os.path.getsize(p)/1e6:.1f} MB)',
                              flush=True)
            except Exception as exc:
                print('backup error:', exc)
            time.sleep(300)

    threading.Thread(target=backup_loop, daemon=True).start()

    # ---- pick strategy: DDP with all GPUs when run as a script ----
    n_gpu = torch.cuda.device_count()
    print('GPUs detected:', n_gpu)
    if USE_ALL_GPUS and n_gpu >= 2:
        strategy, devices = 'ddp', n_gpu
    else:
        strategy, devices = 'auto', 1
    print('strategy:', strategy, 'devices:', devices)

    from rfdetr import RFDETRBase

    model = RFDETRBase()
    model.train(
        dataset_dir=str(PREPARED),
        epochs=EPOCHS,
        batch_size=BATCH_SIZE,
        grad_accum_steps=GRAD_ACCUM,
        resolution=RESOLUTION,
        devices=devices,
        strategy=strategy,
        multi_scale=False,
        num_workers=2,
        output_dir=OUT,
        lr=0.0001,
        weight_decay=0.0001,
        early_stopping=True,
        early_stopping_patience=10,
        resume=RESUME,
    )
    print('Training complete')
