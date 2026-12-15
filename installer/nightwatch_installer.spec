# NightWatchSetup.spec
# Build: venv\Scripts\pyinstaller installer\nightwatch_installer.spec --noconfirm
# Output: dist\NightWatchSetup\NightWatchSetup.exe (copies dist\NightWatch\ at install time)
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(SPECPATH, "nightwatch_installer.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[
        (os.path.join(ROOT, "packaging", "legal"), "legal"),
        (os.path.join(ROOT, "app", "assets"), "app/assets"),
    ],
    hiddenimports=[
        "PyQt6.QtCore",
        "PyQt6.QtGui",
        "PyQt6.QtWidgets",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The wizard only needs PyQt6 + the stdlib. Keep the setup small by
    # excluding everything the main app drags in.
    excludes=[
        "tkinter",
        "_tkinter",
        "Tkinter",
        "torch",
        "torchvision",
        "cv2",
        "numpy",
        "scipy",
        "matplotlib",
        "av",
        "transformers",
        "tokenizers",
        "ultralytics",
        "polars",
        "rfdetr",
        "supervision",
        "pywhatkit",
        "requests",
        "PIL",
        "pandas",
        "onnxruntime",
        "flask",
        "wikipedia",
        "yaml",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NightWatchSetup",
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
    name="NightWatchSetup",
)
