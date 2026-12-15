import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np

try:
    from PyQt6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

from app.license import generate_key
from app.vision.detector import (
    FIRE_TYPE,
    PERSON_TYPE,
    SMOKE_TYPE,
    WEAPON_TYPE,
    Detection,
    Detector,
)

try:
    from test_ui_smoke import sample_config
except ImportError:  # running as a package module
    from tests.test_ui_smoke import sample_config  # type: ignore


def _valid_config(tmp: str):
    config = sample_config()
    config.license_key_file = Path(tmp) / "license.json"
    config.license_key_file.write_text(
        json.dumps(
            {
                "license_key": generate_key(
                    "Test", date.today() + timedelta(days=30), "test-secret"
                )
            }
        ),
        encoding="utf-8",
    )
    config.verification_dir = Path(tmp) / "verification"
    return config


def _color_sample(path: Path, bgr) -> None:
    frame = np.zeros((60, 80, 3), dtype=np.uint8)
    frame[:, :] = bgr
    cv2.imwrite(str(path), frame)


# Folder name -> BGR colour the sample is painted, so the stub's detections
# genuinely depend on each sample image's content.
SAMPLE_COLORS = {
    "person": (0, 255, 0),
    "weapon": (255, 0, 0),
    "fire": (0, 0, 255),
    "smoke": (128, 128, 128),
}


class ColorDetector(Detector):
    """Detects a class from the image's flat colour (no model needed)."""

    def detect(self, frame):
        b, g, r = frame[0, 0].tolist()
        if g > 100 and r < 80 and b < 80:
            return [Detection(PERSON_TYPE, 0.9, [5, 5, 20, 30])]
        if b > 100 and r < 80 and g < 80:
            return [Detection(WEAPON_TYPE, 0.8, [5, 5, 20, 30])]
        return []

    def detect_hazard(self, frame):
        b, g, r = frame[0, 0].tolist()
        if r > 100 and g < 80 and b < 80:
            return [Detection(FIRE_TYPE, 0.9, [5, 5, 20, 30])]
        if r > 80 and abs(r - b) < 30 and abs(g - b) < 30:
            return [Detection(SMOKE_TYPE, 0.7, [5, 5, 20, 30])]
        return []


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class VerificationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = _valid_config(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_samples(self, folder: str, count: int, bgr=None) -> None:
        root = self._config.verification_dir / folder
        root.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            _color_sample(root / f"{folder}_{i}.jpg", bgr or SAMPLE_COLORS[folder])

    def _pump_until(self, predicate, timeout: float = 10.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def _run_verification(self, window):
        patcher = mock.patch(
            "app.vision.verify.build_detector", return_value=ColorDetector()
        )
        patcher.start()
        try:
            window.verify_button.click()
            self.assertTrue(
                self._pump_until(
                    lambda: "Overall:" in window.verify_result_label.text()
                ),
                f"verification never finished; label={window.verify_result_label.text()!r}",
            )
        finally:
            patcher.stop()

    def test_button_runs_verification_and_reports_pass(self) -> None:
        from app.ui.main_window import MainWindow

        for folder in SAMPLE_COLORS:
            self._write_samples(folder, 2)

        window = MainWindow(self._config)
        window.show()
        try:
            self._run_verification(window)
            self.assertIn("Overall: PASS", window.verify_result_label.text())
            self.assertIn("PERSON: recall 100%", window.verify_result_label.text())

            report = Path(window.verify_result_label.text().split("report: ")[1].split(")")[0])
            self.assertTrue(report.exists())
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertTrue(data["passed"])
            self.assertEqual({e["object_type"] for e in data["per_class"]},
                             {PERSON_TYPE, WEAPON_TYPE, FIRE_TYPE, SMOKE_TYPE})
        finally:
            window.close()

    def test_bad_samples_show_overall_fail(self) -> None:
        from app.ui.main_window import MainWindow

        self._write_samples("person", 2, bgr=(0, 0, 0))  # undetectable
        self._write_samples("weapon", 2)
        self._write_samples("fire", 2)
        self._write_samples("smoke", 2)

        window = MainWindow(self._config)
        window.show()
        try:
            self._run_verification(window)
            self.assertIn("Overall: FAIL", window.verify_result_label.text())
            self.assertIn("PERSON: recall 0%", window.verify_result_label.text())
        finally:
            window.close()

    def test_missing_sample_directory_fails(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)  # verification_dir not created
        window.show()
        try:
            self._run_verification(window)
            self.assertIn("Overall: FAIL", window.verify_result_label.text())
        finally:
            window.close()

    def test_detector_error_is_shown(self) -> None:
        from app.ui.main_window import MainWindow

        self._write_samples("fire", 1)

        def _boom(config):
            raise RuntimeError("detector unavailable")

        window = MainWindow(self._config)
        window.show()
        try:
            with mock.patch("app.vision.verify.build_detector", side_effect=_boom):
                window.verify_button.click()
                self.assertTrue(
                    self._pump_until(
                        lambda: window.verify_result_label.text().startswith(
                            "Verification failed"
                        )
                    )
                )
            self.assertIn("Verification failed: detector unavailable",
                          window.verify_result_label.text())
        finally:
            window.close()

    def test_second_start_while_running_is_ignored(self) -> None:
        from app.ui.main_window import MainWindow

        self._write_samples("fire", 2)

        detector_started = threading.Event()
        allow_detector_to_finish = threading.Event()

        class BlockingDetector(ColorDetector):
            def detect_hazard(self, frame):
                detector_started.set()
                allow_detector_to_finish.wait(timeout=5)
                return super().detect_hazard(frame)

        window = MainWindow(self._config)
        window.show()
        try:
            patcher = mock.patch(
                "app.vision.verify.build_detector", return_value=BlockingDetector()
            )
            patcher.start()
            try:
                window._on_run_verification()
                self.assertTrue(
                    self._pump_until(detector_started.is_set)
                )
                self.assertFalse(window.verify_button.isEnabled())
                running_worker = window._verify_worker
                window._on_run_verification()  # guard must return early
                self.assertIs(window._verify_worker, running_worker)
                allow_detector_to_finish.set()
                self.assertTrue(
                    self._pump_until(
                        lambda: "Overall:" in window.verify_result_label.text()
                    )
                )
                self.assertTrue(window.verify_button.isEnabled())
            finally:
                allow_detector_to_finish.set()
                patcher.stop()
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
