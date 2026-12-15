import os
import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig
from app.pipeline import Pipeline
from app.vision.detector import Detection, Detector

MP4 = r"C:\Users\DELL\Desktop\bisinesss\AI CCTV\videos\EarthCam Live_ New Orleans Balcony View_2700_3300.mp4"


def _config(tmp: str) -> AppConfig:
    return AppConfig(
        source=MP4,
        width=640,
        height=480,
        read_timeout_sec=5.0,
        reconnect_attempts=2,
        reconnect_delay_sec=1.0,
        analyze_fps=1.0,
        detector_name="yolo",
        detect_classes=["person"],
        confidence_threshold=0.5,
        rfdetr_model_size="nano",
        rfdetr_checkpoint=None,
        yolo_weights="yolov8n",
        geofence_points=[],
        geofence_mode="none",
        geofence_line=[],
        night_window_enabled=True,
        night_start="21:00",
        night_end="06:00",
        debounce_required_seconds=3.0,
        debounce_cooldown_seconds=60.0,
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


class _StubDetector(Detector):
    def detect(self, frame):
        return [Detection(type="PERSON", confidence=0.9, bbox=[1.0, 2.0, 3.0, 4.0])]


@unittest.skipIf(not os.path.exists(MP4), "test video not present")
class PipelineSplitTests(unittest.TestCase):
    """The UI AI worker now reads (display) and analyzes (AI) separately, so
    the live view never waits on inference. Pipeline must support both paths
    independently while next_frame() (CLI) keeps working."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = _config(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_read_frame_returns_frames_without_analyzing(self) -> None:
        pipeline = Pipeline(
            config=self._config,
            detector=_StubDetector(),
            source=self._config.source,
        )
        pipeline.connect()
        try:
            frame = pipeline.read_frame()
            self.assertIsNotNone(frame)
            self.assertEqual(frame.ndim, 3)
            self.assertEqual(frame.dtype, "uint8")
        finally:
            pipeline.stop()

    def test_analyze_returns_detections_on_a_plain_frame(self) -> None:
        pipeline = Pipeline(
            config=self._config,
            detector=_StubDetector(),
            source=self._config.source,
        )
        pipeline.connect()
        try:
            frame = pipeline.read_frame()
            result = pipeline.analyze(frame)
            self.assertTrue(result.analyzed)
            self.assertEqual(len(result.detections), 1)
            self.assertEqual(result.detections[0].type, "PERSON")
        finally:
            pipeline.stop()

    def test_next_frame_still_returns_display_frames_for_cli(self) -> None:
        pipeline = Pipeline(
            config=self._config,
            detector=_StubDetector(),
            source=self._config.source,
        )
        pipeline.connect()
        try:
            result = pipeline.next_frame()
            self.assertIsNotNone(result)
            self.assertIsNotNone(result.frame)
            self.assertIsInstance(result.detections, list)
        finally:
            pipeline.stop()


if __name__ == "__main__":
    unittest.main()
