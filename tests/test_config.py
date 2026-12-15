import tempfile
import unittest
from pathlib import Path

import yaml

from app.config import load_config, save_config


class ConfigRoundTripTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._path = Path(self._tmp.name) / "config.yaml"

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, data):
        self._path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def test_new_territory_and_class_fields_round_trip(self):
        self._write(
            {
                "camera": {"source": "rtsp://cam"},
                "model": {"detector": "yolo", "classes": ["person"]},
                "geofence": {
                    "mode": "line",
                    "points": [[1, 1], [2, 2], [3, 1]],
                    "line": [[100, 200], [300, 200]],
                },
            }
        )
        config = load_config(self._path)
        self.assertEqual(config.detector_name, "yolo")
        self.assertEqual(config.detect_classes, ["person"])
        self.assertEqual(config.geofence_mode, "line")
        self.assertEqual(config.geofence_line, [(100.0, 200.0), (300.0, 200.0)])
        self.assertEqual(config.geofence_points, [(1.0, 1.0), (2.0, 2.0), (3.0, 1.0)])

        save_config(config, self._path)
        reloaded = load_config(self._path)
        self.assertEqual(reloaded.detector_name, "yolo")
        self.assertEqual(reloaded.detect_classes, ["person"])
        self.assertEqual(reloaded.geofence_mode, "line")
        self.assertEqual(reloaded.geofence_line, [(100.0, 200.0), (300.0, 200.0)])
        self.assertEqual(reloaded.geofence_points, [(1.0, 1.0), (2.0, 2.0), (3.0, 1.0)])

    def test_missing_geofence_defaults(self):
        self._write({"camera": {"source": "0"}})
        config = load_config(self._path)
        self.assertEqual(config.geofence_mode, "none")
        self.assertEqual(config.geofence_line, [])
        self.assertEqual(config.detect_classes, ["person"])

    def test_multi_camera_sources_round_trip(self):
        self._write(
            {
                "camera": {
                    "source": "cam-a",
                    "sources": [
                        {
                            "name": "Front Door",
                            "source": "rtsp://front",
                            "enabled": True,
                            "ai_enabled": True,
                            "territory": {
                                "mode": "area",
                                "points": [[1, 1], [2, 2], [3, 1]],
                                "line": [],
                            },
                        },
                        {
                            "name": "Back Door",
                            "source": "rtsp://back",
                            "enabled": True,
                            "ai_enabled": False,
                            "territory": {"mode": "none", "points": [], "line": []},
                        },
                    ],
                }
            }
        )
        config = load_config(self._path)
        self.assertEqual(len(config.sources), 2)
        first, second = config.sources
        self.assertEqual(first.name, "Front Door")
        self.assertEqual(first.source, "rtsp://front")
        self.assertTrue(first.ai_enabled)
        self.assertEqual(first.territory_mode, "area")
        self.assertEqual(first.territory_points, [(1.0, 1.0), (2.0, 2.0), (3.0, 1.0)])
        self.assertFalse(second.ai_enabled)
        self.assertEqual(second.territory_mode, "none")

        # camera[0]'s territory is mirrored into the legacy global geofence.
        self.assertEqual(config.geofence_mode, "area")
        self.assertEqual(config.geofence_points, [(1.0, 1.0), (2.0, 2.0), (3.0, 1.0)])

        save_config(config, self._path)
        reloaded = load_config(self._path)
        self.assertEqual(len(reloaded.sources), 2)
        self.assertEqual(reloaded.sources[1].ai_enabled, False)
        self.assertEqual(reloaded.sources[0].territory_mode, "area")
        self.assertEqual(reloaded.geofence_points, [(1.0, 1.0), (2.0, 2.0), (3.0, 1.0)])

    def test_legacy_single_source_creates_one_camera(self):
        self._write(
            {
                "camera": {"source": "footage.mp4"},
                "geofence": {"mode": "line", "points": [], "line": [[100, 200], [300, 200]]},
            }
        )
        config = load_config(self._path)
        self.assertEqual(len(config.sources), 1)
        self.assertEqual(config.sources[0].name, "Main Camera")
        self.assertEqual(config.sources[0].source, "footage.mp4")
        self.assertEqual(config.sources[0].territory_mode, "line")

    def test_threat_and_performance_defaults(self):
        self._write({"camera": {"source": "0"}})
        config = load_config(self._path)
        self.assertEqual(config.display_target_fps, 24)
        self.assertEqual(config.ai_inference_timeout_sec, 5.0)
        self.assertEqual(config.ai_slow_passes_before_degrade, 3)
        self.assertTrue(config.fire_smoke_enabled)
        self.assertEqual(config.fire_smoke_interval_sec, 3.0)
        self.assertEqual(config.fire_smoke_degraded_interval_sec, 15.0)
        self.assertTrue(config.weapon_refine_enabled)
        self.assertEqual(config.refine_margin_scale, 0.3)
        self.assertEqual(config.refine_confidence_threshold, 0.6)
        self.assertEqual(config.max_refine_boxes, 8)
        self.assertEqual(config.fire_smoke_required_seconds, 2.0)
        self.assertEqual(config.fire_smoke_cooldown_seconds, 60.0)
        self.assertEqual(config.loiter_seconds, 30.0)
        self.assertEqual(config.loiter_cooldown_seconds, 120.0)
        self.assertEqual(config.class_confidences, {})
        self.assertEqual(config.verification_dir, Path("data/verification"))

    def test_threat_and_performance_round_trip(self):
        self._write(
            {
                "camera": {"source": "rtsp://cam"},
                "performance": {
                    "display_target_fps": 30,
                    "ai_inference_timeout_sec": 4.5,
                    "ai_slow_passes_before_degrade": 5,
                },
                "threat": {
                    "fire_smoke_enabled": False,
                    "fire_smoke_interval_sec": 5.0,
                    "fire_smoke_degraded_interval_sec": 20.0,
                    "weapon_refine_enabled": False,
                    "refine_margin_scale": 0.5,
                    "refine_confidence_threshold": 0.7,
                    "max_refine_boxes": 4,
                    "fire_smoke_required_seconds": 1.5,
                    "fire_smoke_cooldown_seconds": 90.0,
                    "loiter_seconds": 45.0,
                    "loiter_cooldown_seconds": 180.0,
                    "class_confidences": {"person": 0.4, "weapon": 0.6},
                    "verification_dir": "data/custom_verify",
                },
            }
        )
        config = load_config(self._path)
        self.assertEqual(config.display_target_fps, 30)
        self.assertEqual(config.ai_inference_timeout_sec, 4.5)
        self.assertEqual(config.ai_slow_passes_before_degrade, 5)
        self.assertFalse(config.fire_smoke_enabled)
        self.assertEqual(config.fire_smoke_interval_sec, 5.0)
        self.assertEqual(config.fire_smoke_degraded_interval_sec, 20.0)
        self.assertFalse(config.weapon_refine_enabled)
        self.assertEqual(config.refine_margin_scale, 0.5)
        self.assertEqual(config.refine_confidence_threshold, 0.7)
        self.assertEqual(config.max_refine_boxes, 4)
        self.assertEqual(config.fire_smoke_required_seconds, 1.5)
        self.assertEqual(config.fire_smoke_cooldown_seconds, 90.0)
        self.assertEqual(config.loiter_seconds, 45.0)
        self.assertEqual(config.loiter_cooldown_seconds, 180.0)
        self.assertEqual(config.class_confidences, {"person": 0.4, "weapon": 0.6})
        self.assertEqual(config.verification_dir, Path("data/custom_verify"))

        save_config(config, self._path)
        reloaded = load_config(self._path)
        self.assertEqual(reloaded.display_target_fps, 30)
        self.assertEqual(reloaded.ai_inference_timeout_sec, 4.5)
        self.assertEqual(reloaded.ai_slow_passes_before_degrade, 5)
        self.assertFalse(reloaded.fire_smoke_enabled)
        self.assertEqual(reloaded.fire_smoke_interval_sec, 5.0)
        self.assertEqual(reloaded.fire_smoke_degraded_interval_sec, 20.0)
        self.assertEqual(reloaded.class_confidences, {"person": 0.4, "weapon": 0.6})
        self.assertEqual(reloaded.verification_dir, Path("data/custom_verify"))


if __name__ == "__main__":
    unittest.main()
