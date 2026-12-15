# NightWatch.spec
# Build: venv\Scripts\pyinstaller packaging\NightWatch.spec --noconfirm
# Output: dist\NightWatch\NightWatch.exe (run next to config.yaml + data\)
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# Only the checkpoints actually referenced by config.yaml are bundled; the
# models/ folder also holds stale duplicates that would add ~127 MB each.
MODEL_FILES = [
    (os.path.join(ROOT, "yolov8n.pt"), "."),          # person + vehicles (COCO)
    (os.path.join(ROOT, "models", "fire_smoke_rfdetr.pt"), "models"),  # fire + smoke
]

# Shipped config must never carry the build machine's camera paths or secrets.
_SHIPPED_CONFIG = os.path.join(ROOT, "packaging", "default", "config.yaml")
assert os.path.isfile(_SHIPPED_CONFIG), (
    f"missing shipping config: {_SHIPPED_CONFIG}"
)
_with_text = open(_SHIPPED_CONFIG, encoding="utf-8").read()
for _forbidden in ("whatsapp_cloud_token: cyhf", "Users/DELL", "Users\\DELL"):
    assert _forbidden not in _with_text, (
        f"shipping config leaks {_forbidden!r} - fix packaging/default/config.yaml"
    )

a = Analysis(
    [os.path.join(ROOT, "app", "ui", "app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[
        # Ship the CLEAN default, never the live dev config.yaml (that one
        # holds build-machine camera paths and would leak them to customers).
        # The source file MUST be named config.yaml and the target must be "."
        # - PyInstaller treats the datas target as a directory, so a target of
        # "config.yaml" silently creates a FOLDER named config.yaml, the app
        # then fails to copy it and falls back to an empty config.
        (os.path.join(ROOT, "packaging", "default", "config.yaml"), "."),
        (os.path.join(ROOT, "data"), "data"),
        # Demo clip so the build has a working source with no camera/network.
        (os.path.join(ROOT, "demo"), "demo"),
        *MODEL_FILES,
        (os.path.join(ROOT, "app", "assets"), "app/assets"),
        # rfdetr ships yaml/py config it reads at runtime; copy the package as
        # data as well as an import so the fire/smoke model loads when frozen.
        (os.path.join(ROOT, "venv", "Lib", "site-packages", "rfdetr"), "rfdetr"),
    ],
    hiddenimports=[
        "PyQt6.QtCore",
        "PyQt6.QtGui",
        "PyQt6.QtWidgets",
        "cv2",

        # Person + vehicles. ultralytics is imported lazily inside
        # YOLODetector.__init__, so name it here; pyinstaller-hooks-contrib
        # ships hook-ultralytics.py which pulls in the cfg/ assets.
        "ultralytics",
        "ultralytics.utils",
        "ultralytics.engine",

        # Fire + smoke hazard model.
        "rfdetr",

        "yaml",
        "av",
        "av._core",
        "app.vision.factory",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Default detector is RF-DETR (see app/vision/factory.py + the
    # config `model.detector`). Both person+weapon and fire/smoke weights
    # are bundled in the `models/` folder. yolov8n.pt is also bundled
    # for YOLO mode. torch.utils.tensorboard is optional and stays excluded.
    # torch.profiler and torch.onnx MUST NOT be excluded:
    # torch/__init__.py imports profiler unconditionally (`from torch import
    # profiler`), and ultralytics' inference warmup imports torchvision, whose
    # ops package does `from torch.onnx import symbolic_opset11` - excluding
    # either breaks `import torch` / YOLO inference in the frozen exe.
    excludes=[
        "tkinter",
        "_tkinter",
        "Tkinter",
        "torch.utils.tensorboard",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NightWatch",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="NightWatch",
)
