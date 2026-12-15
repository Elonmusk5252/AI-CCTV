import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.config import AppConfig
from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE, Detection, Detector
from app.vision.verify import (
    MIN_RECALL,
    CLASS_FOLDERS,
    VerificationEntry,
    VerificationSummary,
    run_verification,
)


def _config(tmp: str) -> AppConfig:
    return AppConfig(
        source="rtsp://stub",
        width=640,
        height=480,
        read_timeout_sec=3.0,
        reconnect_attempts=1,
        reconnect_delay_sec=1.0,
        analyze_fps=1.0,
        detector_name="stub",
        detect_classes=["person"],
        confidence_threshold=0.5,
        rfdetr_model_size="nano",
        rfdetr_checkpoint=None,
        yolo_weights="yolov8n",
        geofence_points=[],
        geofence_mode="none",
        geofence_line=[],
        night_window_enabled=False,
        night_start="21:00",
        night_end="06:00",
        debounce_required_seconds=0.0,
        debounce_cooldown_seconds=0.0,
        alert_channel="log",
        whatsapp_number="",
        whatsapp_wait_time=20,
        whatsapp_close_time=10,
        whatsapp_cloud_phone_id="",
        whatsapp_cloud_token="",
        whatsapp_cloud_template="nightwatch_alert",
        whatsapp_cloud_language="en",
        license_grace_days=7,
        license_secret="test-secret",
        license_key_file=Path(tmp) / "license.json",
        license_online_enabled=False,
        license_online_endpoint="",
        license_online_timeout_sec=4,
        license_online_fallback_offline=True,
        cloud_enabled=False,
        cloud_endpoint="",
        cloud_heartbeat_interval_sec=300,
        store_database=Path(tmp) / "events.db",
        snapshots_directory=Path(tmp) / "snapshots",
        log_level="INFO",
        verification_dir=str(Path(tmp) / "verification"),
    )


def _make_image(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2_path = _try_cv2_imwrite(path)
    if cv2_path is None:  # pragma: no cover - defensive fallback
        path.write_bytes(b"not-an-image")


def _try_cv2_imwrite(path: Path):
    try:
        import cv2

        cv2.imwrite(str(path), np.zeros((32, 32, 3), dtype=np.uint8))
        return True
    except Exception:  # pragma: no cover
        return None


class _PerClassDetector(Detector):
    """Returns one detection of `object_type` per image, plus optional extras.

    `extras` maps object types to fire on specific folder names (to model
    false positives), keyed by folder -> set of extra types.
    """

    def __init__(self, object_type: str, extras=None):
        self.object_type = object_type
        self.extras = extras or {}

    def detect(self, frame):
        return [Detection(self.object_type, 0.9, [1, 1, 10, 10])]

    def detect_hazard(self, frame):
        return []


class AlwaysDetectDetector(Detector):
    """Returns a detection of the type matching the folder the image is in."""

    def detect(self, frame):
        return []

    def detect_hazard(self, frame):
        return []


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._root = Path(self._tmp.name)
        self._config = _config(self._root)

    def tearDown(self):
        self._tmp.cleanup()

    def _seed(self, classes):
        folder_by_type = {object_type: folder for folder, object_type in CLASS_FOLDERS.items()}
        for object_type, count in classes.items():
            folder = folder_by_type[object_type]
            for index in range(count):
                _make_image(self._root / "verification" / folder / f"{index}.jpg")

    def test_thresholds_cover_all_classes(self):
        for object_type in CLASS_FOLDERS.values():
            self.assertIn(object_type, MIN_RECALL)

    def test_perfect_recall_passes(self):
        self._seed({PERSON_TYPE: 3})
        summary = run_verification(
            self._config,
            detector=_PerClassDetector(PERSON_TYPE),
        )
        self.assertIsInstance(summary, VerificationSummary)
        person = next(e for e in summary.per_class if e.object_type == PERSON_TYPE)
        self.assertEqual(person.samples, 3)
        self.assertEqual(person.detected, 3)
        self.assertEqual(person.recall, 1.0)
        self.assertTrue(person.passed)
        self.assertTrue(summary.passed)

    def test_missed_class_fails_gate(self):
        self._seed({PERSON_TYPE: 4, WEAPON_TYPE: 2})
        summary = run_verification(
            self._config,
            detector=_PerClassDetector(PERSON_TYPE),
        )
        weapon = next(e for e in summary.per_class if e.object_type == WEAPON_TYPE)
        self.assertEqual(weapon.detected, 0)
        self.assertEqual(weapon.recall, 0.0)
        self.assertFalse(weapon.passed)
        self.assertFalse(summary.passed)

    def test_partial_recall_below_threshold_fails(self):
        self._seed({FIRE_TYPE: 5})
        # detect fires only in the first 3 of 5 images (60% recall < 80% gate)
        class PartialFire(Detector):
            def __init__(self):
                self._calls = 0

            def detect(self, frame):
                return []

            def detect_hazard(self, frame):
                self._calls += 1
                if self._calls <= 3:
                    return [Detection(FIRE_TYPE, 0.9, [1, 1, 5, 5])]
                return []

        summary = run_verification(self._config, detector=PartialFire())
        fire = next(e for e in summary.per_class if e.object_type == FIRE_TYPE)
        self.assertEqual(fire.detected, 3)
        self.assertAlmostEqual(fire.recall, 0.6)
        self.assertFalse(fire.passed)

    def test_false_positive_lowers_precision_but_not_recall(self):
        self._seed({WEAPON_TYPE: 2, PERSON_TYPE: 2})

        class ConfusedDetector(Detector):
            def detect(self, frame):
                return [Detection(WEAPON_TYPE, 0.9, [1, 1, 5, 5])]

            def detect_hazard(self, frame):
                return []

        summary = run_verification(self._config, detector=ConfusedDetector())
        weapon = next(e for e in summary.per_class if e.object_type == WEAPON_TYPE)
        person = next(e for e in summary.per_class if e.object_type == PERSON_TYPE)
        self.assertEqual(weapon.recall, 1.0)
        # weapon fires on the 2 weapon images (TP) + 2 person images (FP)
        self.assertAlmostEqual(weapon.precision, 0.5)
        self.assertAlmostEqual(person.precision, 0.0)
        self.assertFalse(person.passed)

    def test_missing_directory_fails(self):
        summary = run_verification(self._config, detector=_PerClassDetector(PERSON_TYPE))
        self.assertEqual(summary.per_class, [])
        self.assertFalse(summary.passed)

    def test_report_json_written(self):
        self._seed({PERSON_TYPE: 2})
        summary = run_verification(
            self._config, detector=_PerClassDetector(PERSON_TYPE)
        )
        report_path = Path(summary.report_path)
        self.assertTrue(report_path.exists())
        data = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertIn("passed", data)
        self.assertIn("per_class", data)
        self.assertIn("thresholds", data)

    def test_report_reports_recall_below_gate(self):
        self._seed({SMOKE_TYPE: 2})
        summary = run_verification(self._config, detector=_PerClassDetector(PERSON_TYPE))
        self.assertFalse(summary.passed)
        report_path = Path(summary.report_path)
        data = json.loads(report_path.read_text(encoding="utf-8"))
        smoke = data["per_class"][0]
        self.assertEqual(smoke["object_type"], SMOKE_TYPE)
        self.assertEqual(smoke["recall"], 0.0)
        self.assertEqual(smoke["min_recall"], MIN_RECALL[SMOKE_TYPE])


if __name__ == "__main__":
    unittest.main()
