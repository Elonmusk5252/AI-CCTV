import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.config import AppConfig
from app.events.event import FIRE, LOITERING, SMOKE
from app.pipeline import Pipeline
from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, Detection, Detector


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


class PersonDetector(Detector):
    """Returns a fixed person box; no hazard support."""

    def detect(self, frame):
        return [Detection(PERSON_TYPE, 0.9, [10, 10, 60, 130])]


class HazardDetector(PersonDetector):
    def __init__(self):
        super().__init__()
        self.hazard_calls = 0

    def detect_hazard(self, frame):
        self.hazard_calls += 1
        return [Detection(FIRE_TYPE, 0.92, [20, 20, 45, 45])]


class ThreatPipelineTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_hazard_runs_on_first_analysis_tick(self):
        detector = HazardDetector()
        config = _config(self._root, fire_smoke_required_seconds=0.0)
        pipeline = Pipeline(config=config, detector=detector, source=config.source)
        events = []
        pipeline.on_event = events.append

        result = pipeline.analyze(_frame())
        self.assertTrue(result.analyzed)
        self.assertEqual(detector.hazard_calls, 1)
        self.assertIn(FIRE_TYPE, [d.type for d in result.detections])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, FIRE)

    def test_hazard_respects_its_own_cadence(self):
        detector = HazardDetector()
        config = _config(
            self._root, fire_smoke_interval_sec=3600.0, fire_smoke_required_seconds=0.0
        )
        pipeline = Pipeline(config=config, detector=detector, source=config.source)
        pipeline.analyze(_frame())
        pipeline.analyze(_frame())
        pipeline.analyze(_frame())
        self.assertEqual(detector.hazard_calls, 1)

    def test_fire_smoke_disabled_never_calls_hazard(self):
        detector = HazardDetector()
        config = _config(self._root, fire_smoke_enabled=False)
        pipeline = Pipeline(config=config, detector=detector, source=config.source)
        pipeline.analyze(_frame())
        self.assertEqual(detector.hazard_calls, 0)

    def test_smoke_event_raised(self):
        class SmokeDetector(PersonDetector):
            def detect_hazard(self, frame):
                return [Detection(SMOKE_TYPE, 0.8, [10, 10, 40, 40])]

        config = _config(self._root, fire_smoke_required_seconds=0.0)
        events = []
        pipeline = Pipeline(
            config=config, detector=SmokeDetector(), source=config.source,
            on_event=events.append,
        )
        pipeline.analyze(_frame())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, SMOKE)

    def test_line_crossing_counts_entered(self):
        config = _config(
            self._root,
            geofence_mode="line",
            geofence_line=[(160, 0), (160, 240)],
            fire_smoke_enabled=False,
            loiter_seconds=9999.0,
        )

        class Mover(PersonDetector):
            def __init__(self, boxes):
                self._boxes = boxes
                self._i = 0

            def detect(self, frame):
                box = self._boxes[self._i % len(self._boxes)]
                self._i += 1
                return [Detection(PERSON_TYPE, 0.9, box)]

        detector = Mover([[100, 20, 180, 120], [140, 20, 220, 120]])
        pipeline = Pipeline(config=config, detector=detector, source=config.source)

        first = pipeline.analyze(_frame())
        second = pipeline.analyze(_frame())
        self.assertEqual(first.entered, 0)
        self.assertEqual(second.entered, 1)
        self.assertEqual(second.exited, 0)

    def test_loitering_event_emitted(self):
        config = _config(
            self._root, loiter_seconds=0.0, loiter_cooldown_seconds=0.0,
            fire_smoke_enabled=False,
        )
        events = []
        pipeline = Pipeline(
            config=config, detector=PersonDetector(), source=config.source,
            on_event=events.append,
        )
        pipeline.analyze(_frame())
        self.assertTrue(
            any(event.event_type == LOITERING for event in events), events
        )

    def test_combined_detections_include_hazard_and_person(self):
        detector = HazardDetector()
        config = _config(self._root, fire_smoke_required_seconds=0.0)
        pipeline = Pipeline(config=config, detector=detector, source=config.source)
        result = pipeline.analyze(_frame())
        types = {d.type for d in result.detections}
        self.assertIn(PERSON_TYPE, types)
        self.assertIn(FIRE_TYPE, types)


if __name__ == "__main__":
    unittest.main()
