import unittest

import numpy as np

from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE, Detection
from app.vision.threat_detector import HAZARD_CLASS_MAP, ThreatDetector, crop_with_margin


class FakeDetector:
    """Stub Detector that returns canned detections per call."""

    def __init__(self, results=None, hazard_results=None):
        self.results = results or []
        self.hazard_results = hazard_results or []
        self.detect_calls = 0
        self.hazard_calls = 0

    def detect(self, frame):
        self.detect_calls += 1
        return list(self.results)

    def detect_hazard(self, frame):
        self.hazard_calls += 1
        return list(self.hazard_results)


def make_detection(object_type, x1, y1, x2, y2, confidence=0.9):
    return Detection(
        type=object_type, confidence=confidence, bbox=[x1, y1, x2, y2]
    )


class CropWithMarginTests(unittest.TestCase):
    def test_crop_keeps_bbox_with_margin(self):
        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        crop, offset = crop_with_margin(frame, [50, 50, 60, 60], margin_scale=0.3)
        self.assertIsNotNone(crop)
        self.assertIsNotNone(offset)
        self.assertEqual(offset, (47, 47))
        self.assertEqual(crop.shape, (16, 16, 3))

    def test_crop_clips_at_frame_edges(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        crop, offset = crop_with_margin(frame, [0, 0, 10, 10], margin_scale=0.5)
        self.assertEqual(offset, (0, 0))
        self.assertEqual(crop.shape, (15, 15, 3))

    def test_degenerate_crop_returns_none(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        crop, offset = crop_with_margin(frame, [5, 5, 5, 5], margin_scale=0.3)
        self.assertIsNone(crop)
        self.assertIsNone(offset)

    def test_empty_frame_returns_none(self):
        crop, offset = crop_with_margin(None, [0, 0, 10, 10])
        self.assertIsNone(crop)
        self.assertIsNone(offset)

    def test_hazard_class_map_maps_fire_and_smoke(self):
        self.assertEqual(HAZARD_CLASS_MAP[0], FIRE_TYPE)
        self.assertEqual(HAZARD_CLASS_MAP[1], SMOKE_TYPE)


class ThreatDetectorTests(unittest.TestCase):
    def test_detect_returns_person_and_weapon(self):
        fake = FakeDetector(
            results=[
                make_detection(PERSON_TYPE, 10, 10, 40, 90),
                make_detection(WEAPON_TYPE, 20, 30, 30, 40),
            ]
        )
        detector = ThreatDetector(fake, weapon_refine_enabled=False)
        detections = detector.detect(np.zeros((100, 100, 3), dtype=np.uint8))
        self.assertEqual(len(detections), 2)
        self.assertEqual(detections[0].type, PERSON_TYPE)
        self.assertEqual(detections[1].type, WEAPON_TYPE)

    def test_refine_disabled_when_weapon_already_present(self):
        fake = FakeDetector(
            results=[make_detection(PERSON_TYPE, 10, 10, 40, 90)]
        )
        detector = ThreatDetector(fake, weapon_refine_enabled=True)
        # No refine should be triggered because there is no weapon found but
        # there is a person; fake detect() returns persons only, so refine
        # runs on crops and finds nothing extra.
        detections = detector.detect(np.zeros((100, 100, 3), dtype=np.uint8))
        self.assertEqual(len(detections), 1)
        # With a person + weapon present, refine is skipped entirely.
        fake.results.append(make_detection(WEAPON_TYPE, 20, 30, 30, 40))
        detections = detector.detect(np.zeros((100, 100, 3), dtype=np.uint8))
        self.assertEqual(len(detections), 2)

    def test_detect_hazard_returns_fire_smoke(self):
        fake = FakeDetector(
            hazard_results=[
                make_detection(FIRE_TYPE, 0, 0, 10, 10),
                make_detection(SMOKE_TYPE, 50, 50, 60, 60),
            ]
        )
        detector = ThreatDetector(fake, hazard=fake)
        hazards = detector.detect_hazard(np.zeros((100, 100, 3), dtype=np.uint8))
        self.assertEqual(len(hazards), 2)
        self.assertEqual({h.type for h in hazards}, {FIRE_TYPE, SMOKE_TYPE})
        self.assertEqual(fake.hazard_calls, 1)

    def test_detect_hazard_without_model_returns_empty(self):
        fake = FakeDetector()
        detector = ThreatDetector(fake, hazard=None)
        self.assertEqual(detector.detect_hazard(np.zeros((1, 1, 3), dtype=np.uint8)), [])

    def test_empty_frame_raises(self):
        detector = ThreatDetector(FakeDetector())
        with self.assertRaises(ValueError):
            detector.detect(np.zeros((0, 0, 3), dtype=np.uint8))
        with self.assertRaises(ValueError):
            detector.detect_hazard(np.zeros((0, 0, 3), dtype=np.uint8))

    def test_refine_applies_confidence_threshold(self):
        # Fake that returns a low-confidence weapon when detecting the crop.
        class LowConfidenceRefine(FakeDetector):
            def detect(self, frame):
                if frame.shape[0] < 50:  # the crop
                    return [
                        make_detection(WEAPON_TYPE, 1, 1, 5, 5, confidence=0.4)
                    ]
                return [make_detection(PERSON_TYPE, 10, 10, 40, 90)]

        detector = ThreatDetector(
            LowConfidenceRefine(),
            refine_confidence_threshold=0.6,
            max_refine_boxes=4,
        )
        detections = detector.detect(np.zeros((200, 200, 3), dtype=np.uint8))
        # Only the person; the low-confidence weapon crop result is filtered.
        self.assertEqual([d.type for d in detections], [PERSON_TYPE])


if __name__ == "__main__":
    unittest.main()
