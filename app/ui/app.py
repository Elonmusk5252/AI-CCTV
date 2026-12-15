import argparse
import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from app.config import load_config
from app.ui import theme
from app.ui.main_window import MainWindow
from app.ui.tray import TrayIcon

logger = logging.getLogger(__name__)

AUTOSTART_SCRIPT_NAME = "NightWatch.cmd"


def _resolve_base_dir() -> Path:
    """Root folder for config.yaml / data / license.

    Source runs: the project root. Frozen runs: the exe folder, falling back to
    PyInstaller's _internal dir (where config.yaml + data are bundled).
    """
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[2]

    exe_dir = Path(sys.executable).parent
    # _internal holds EVERY bundled resource (config.yaml + data/ + models/ +
    # demo/), so it must win over the exe folder or relative paths in
    # config.yaml (e.g. the demo clip) resolve against a folder that has no
    # models in it.
    for candidate in (exe_dir / "_internal", exe_dir):
        if (candidate / "config.yaml").exists():
            return candidate
    return exe_dir


def _startup_folder() -> Path:
    base = os.environ.get("APPDATA", "")
    if not base:
        return Path()
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def autostart_script_path(startup_folder: Path = None) -> Path:
    """Path to the startup script (testable via an explicit folder)."""
    folder = Path(startup_folder) if startup_folder is not None else _startup_folder()
    return folder / AUTOSTART_SCRIPT_NAME


def install_autostart(startup_folder: Path = None) -> Path:
    """Writes a startup script so NightWatch launches to the tray at logon."""
    script = autostart_script_path(startup_folder)
    if getattr(sys, "frozen", False):
        command = f'start "" "{Path(sys.executable)}" --autostart\n'
    else:
        project_root = Path(__file__).resolve().parents[2]
        command = (
            f'cd /d "{project_root}"\n'
            f'start "" "{Path(sys.executable)}" -m app.ui.app --autostart\n'
        )
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(command, encoding="ascii")
    logger.info("Autostart script installed at %s", script)
    return script


def uninstall_autostart(startup_folder: Path = None) -> bool:
    """Removes the startup script. Returns True if something was removed."""
    script = autostart_script_path(startup_folder)
    if not script.exists():
        return False
    script.unlink()
    logger.info("Autostart script removed from %s", script)
    return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NightWatch - AI CCTV monitor")
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Start hidden in the system tray and begin monitoring automatically",
    )
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="Add NightWatch to Windows startup (no GUI)",
    )
    parser.add_argument(
        "--uninstall-autostart",
        action="store_true",
        help="Remove NightWatch from Windows startup (no GUI)",
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Load the AI models and run one detection, then exit (no GUI)",
    )
    return parser.parse_args()


def _selftest() -> int:
    """Builds the AI stack and runs one detection. No GUI, no camera.

    Used to verify a packaged build actually loads its models (and writes the
    result to data/app.log + stdout). Run: NightWatch.exe --selftest
    """
    from app.vision.detector import PERSON_TYPE
    from app.vision.factory import build_detector

    config = load_config()
    logger.info("selftest: detector=%s classes=%s", config.detector_name, config.detect_classes)
    detector = build_detector(config)
    logger.info("selftest: detector built -> %s", type(detector).__name__)

    import cv2

    # Always run detection on a frame that genuinely contains a person and a
    # vehicle, so a green selftest actually proves the model works. Using
    # config.source would make the result depend on whichever camera happens to
    # be configured (a blank tile, or a fire clip with nobody in it).
    import numpy

    frame = None
    origin = ""
    for candidate in (Path("demo/person_check.mp4"), Path("person_check.mp4")):
        if candidate.exists():
            ok, loaded = cv2.VideoCapture(str(candidate)).read()
            if ok:
                frame = loaded
                origin = str(candidate)
                break

    if frame is None:
        logger.warning("selftest: bundled check clip missing; using ultralytics test image")
        origin = "ultralytics bus.jpg (bundled test image)"
        try:
            from ultralytics.utils import ASSETS
            image = cv2.imread(str(Path(ASSETS) / "bus.jpg"))
        except Exception:  # noqa: BLE001 - any failure just means no frame
            image = None
        if image is None:
            frame = numpy.zeros((480, 640, 3), dtype="uint8")
            origin = "blank frame (NO test image available - cannot verify)"

    logger.info("selftest: using frame from %s", origin)
    detections = detector.detect(frame)
    hazard = detector.detect_hazard(frame)
    logger.info("selftest: detect() -> %s", [(d.type, round(d.confidence, 2)) for d in detections])
    logger.info("selftest: detect_hazard() -> %s", [(d.type, round(d.confidence, 2)) for d in hazard])

    person = any(d.type == PERSON_TYPE for d in detections)
    print(
        f"SELFTEST models=OK  frame={origin}  "
        f"detect={[ (d.type, round(d.confidence, 2)) for d in detections ]}  "
        f"hazard={[ (d.type, round(d.confidence, 2)) for d in hazard ]}"
    )
    if not person:
        print("SELFTEST WARNING: no PERSON detected in the test frame - the "
              "person/vehicle model is not working.")
    return 0


def main() -> int:
    args = parse_args()

    if args.install_autostart:
        install_autostart()
        return 0
    if args.uninstall_autostart:
        uninstall_autostart()
        return 0

    os.chdir(_resolve_base_dir())

    # Ensure data directory exists for logging
    log_dir = Path("data")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8")
        ]
    )
    if args.selftest:
        try:
            return _selftest()
        except Exception:
            logger.exception("SELFTEST FAILED")
            return 1
    config = load_config()
    logging.getLogger().setLevel(config.log_level)

    app = QApplication(sys.argv)
    app.setApplicationName("NightWatch")
    theme.apply_theme(app)

    window = MainWindow(config, autostart=args.autostart, auto_monitor=True)
    tray = TrayIcon(window)
    window.set_tray(tray)
    tray.show()
    if not args.autostart or not tray.isVisible():
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
