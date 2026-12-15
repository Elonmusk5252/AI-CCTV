import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from app.config import AppConfig
from app.pipeline import Pipeline
from app.vision.detector import FIRE_TYPE, PERSON_TYPE, Detection, Detector


def _config(tmp: str, **overrides) -> AppConfig:
    values = dict(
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
    )
    values.update(overrides)
    return AppConfig(**values)


def _frame() -> np.ndarray:
    return np.zeros((240, 320, 3), dtype=np.uint8)


class ToggleableDetector(Detector):
    """detect() sleeps only while `slow` is set; can also report a hazard."""

    def __init__(self, sleep_sec: float = 0.2):
        self.slow = True
        self._sleep_sec = sleep_sec
        self.hazard_calls = 0

    def detect(self, frame):
        if self.slow:
            time.sleep(self._sleep_sec)
        return [Detection(PERSON_TYPE, 0.9, [10, 10, 60, 130])]

    def detect_hazard(self, frame):
        self.hazard_calls += 1
        return [Detection(FIRE_TYPE, 0.92, [20, 20, 45, 45])]


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def _pipeline(self, detector: Detector, **overrides) -> Pipeline:
        defaults = dict(
            fire_smoke_required_seconds=0.0,
            ai_inference_timeout_sec=0.01,
            ai_slow_passes_before_degrade=2,
        )
        defaults.update(overrides)
        config = _config(self._root, **defaults)
        return Pipeline(config=config, detector=detector, source=config.source)

    def test_not_degraded_until_slow_passes_stack(self):
        detector = ToggleableDetector()
        pipeline = self._pipeline(detector)

        pipeline.analyze(_frame())
        self.assertFalse(pipeline.degraded)

        pipeline.analyze(_frame())
        self.assertTrue(pipeline.degraded)

    def test_fast_passes_never_degrade(self):
        detector = ToggleableDetector()
        detector.slow = False
        pipeline = self._pipeline(detector)

        for _ in range(5):
            pipeline.analyze(_frame())
        self.assertFalse(pipeline.degraded)

    def test_one_slow_pass_does_not_degrade(self):
        detector = ToggleableDetector()
        pipeline = self._pipeline(
            detector, ai_slow_passes_before_degrade=3
        )
        pipeline.analyze(_frame())
        self.assertFalse(pipeline.degraded)
        self.assertEqual(pipeline._consecutive_slow, 1)

    def test_fast_pass_recovers_from_degraded(self):
        detector = ToggleableDetector()
        pipeline = self._pipeline(detector)

        pipeline.analyze(_frame())
        pipeline.analyze(_frame())
        self.assertTrue(pipeline.degraded)

        detector.slow = False
        pipeline.analyze(_frame())
        self.assertFalse(pipeline.degraded)
        self.assertEqual(pipeline._consecutive_slow, 0)

    def test_degraded_widens_hazard_interval(self):
        detector = ToggleableDetector()
        pipeline = self._pipeline(
            detector,
            ai_slow_passes_before_degrade=1,
            fire_smoke_interval_sec=1.0,
            fire_smoke_degraded_interval_sec=1000.0,
        )

        pipeline.analyze(_frame())
        self.assertTrue(pipeline.degraded)
        calls_after_degrade = detector.hazard_calls

        pipeline.analyze(_frame())
        pipeline.analyze(_frame())
        self.assertEqual(detector.hazard_calls, calls_after_degrade)

    def test_healthy_hazard_interval_unchanged(self):
        detector = ToggleableDetector()
        detector.slow = False
        pipeline = self._pipeline(
            detector, fire_smoke_interval_sec=1.0, fire_smoke_degraded_interval_sec=1000.0
        )

        self.assertEqual(pipeline._effective_hazard_interval(), 1.0)

    def test_effective_hazard_interval_uses_normal_when_degraded_value_smaller(self):
        detector = ToggleableDetector()
        pipeline = self._pipeline(
            detector,
            ai_slow_passes_before_degrade=1,
            fire_smoke_interval_sec=30.0,
            fire_smoke_degraded_interval_sec=5.0,
        )

        pipeline.analyze(_frame())
        self.assertTrue(pipeline.degraded)
        self.assertEqual(pipeline._effective_hazard_interval(), 30.0)


if __name__ == "__main__":
    unittest.main()
