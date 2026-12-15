import unittest

from app.rules.fire_smoke_rule import FireSmokeRule
from app.vision.detector import FIRE_TYPE, SMOKE_TYPE, Detection


def _det(kind, confidence):
    return Detection(type=kind, confidence=confidence, bbox=[0, 0, 10, 10])


class PerClassConfidenceTests(unittest.TestCase):
    """`threat.class_confidences` used to be parsed and then ignored, so a model
    that reports fire on an ordinary street scene could not be tuned out."""

    def test_default_has_no_floor(self):
        rule = FireSmokeRule()
        self.assertEqual(rule.evaluate([_det(FIRE_TYPE, 0.05)], now=1.0), None)

    def test_floor_filters_weak_detection(self):
        rule = FireSmokeRule(class_confidences={"fire": 0.75})
        self.assertIsNone(rule.evaluate([_det(FIRE_TYPE, 0.61)], now=1.0))

    def test_strong_detection_still_alerts(self):
        rule = FireSmokeRule(
            required_seconds=0.0, class_confidences={"fire": 0.75}
        )
        event = rule.evaluate([_det(FIRE_TYPE, 0.9)], now=1.0)
        self.assertIsNotNone(event)
        self.assertEqual(event.event_type, "FIRE")

    def test_floors_are_per_class(self):
        rule = FireSmokeRule(
            required_seconds=0.0,
            class_confidences={"fire": 0.75, "smoke": 0.3},
        )
        self.assertIsNone(rule.evaluate([_det(SMOKE_TYPE, 0.2)], now=1.0))
        self.assertIsNotNone(rule.evaluate([_det(SMOKE_TYPE, 0.5)], now=1.0))

    def test_keys_are_case_insensitive(self):
        rule = FireSmokeRule(required_seconds=0.0, class_confidences={"FIRE": 0.75})
        self.assertIsNone(rule.evaluate([_det(FIRE_TYPE, 0.6)], now=1.0))
        self.assertIsNotNone(rule.evaluate([_det(FIRE_TYPE, 0.8)], now=1.0))


if __name__ == "__main__":
    unittest.main()