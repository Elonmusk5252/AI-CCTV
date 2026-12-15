import unittest

from app.rules.intrusion_rule import IntrusionRule, is_within_window
from app.vision.detector import PERSON_TYPE, WEAPON_TYPE, Detection

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
PERSON_IN_ZONE = Detection(type=PERSON_TYPE, confidence=0.9, bbox=[4.0, 4.0, 6.0, 6.0])
PERSON_OUTSIDE_ZONE = Detection(type=PERSON_TYPE, confidence=0.9, bbox=[40.0, 40.0, 60.0, 60.0])
WEAPON_IN_ZONE = Detection(type=WEAPON_TYPE, confidence=0.9, bbox=[4.0, 4.0, 6.0, 6.0])
ABOVE_LINE = Detection(type=PERSON_TYPE, confidence=0.9, bbox=[4.0, 3.0, 6.0, 5.0])  # center (5,4)
BELOW_LINE = Detection(type=PERSON_TYPE, confidence=0.9, bbox=[4.0, 5.0, 6.0, 7.0])  # center (5,6)


class IsWithinWindowTests(unittest.TestCase):
    def test_simple_window(self):
        self.assertTrue(is_within_window(22, "21:00", "06:00"))
        self.assertFalse(is_within_window(12, "21:00", "06:00"))

    def test_wraps_midnight(self):
        self.assertTrue(is_within_window(2, "21:00", "06:00"))
        self.assertFalse(is_within_window(8, "21:00", "06:00"))

    def test_edge_boundaries(self):
        self.assertTrue(is_within_window(21, "21:00", "06:00"))
        self.assertFalse(is_within_window(6, "21:00", "06:00"))

    def test_same_hour_window(self):
        self.assertTrue(is_within_window(5, "05:00", "05:00"))
        self.assertFalse(is_within_window(6, "05:00", "05:00"))


class IntrusionRuleTests(unittest.TestCase):
    def setUp(self):
        self.rule = IntrusionRule(
            geofence_points=SQUARE,
            night_window_enabled=False,
            required_seconds=3.0,
            cooldown_seconds=60.0,
        )

    def test_no_detection_no_event(self):
        self.assertIsNone(self.rule.evaluate([], now=0.0))

    def test_person_outside_zone_no_event(self):
        self.assertIsNone(self.rule.evaluate([PERSON_OUTSIDE_ZONE], now=0.0))

    def test_requires_persistence(self):
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=0.0))
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=1.0))
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=2.5))

    def test_fires_after_required_seconds(self):
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=0.0))
        event = self.rule.evaluate([PERSON_IN_ZONE], now=3.0)
        self.assertIsNotNone(event)
        self.assertEqual(event.event_type, "INTRUSION")

    def test_threat_gap_resets_timer(self):
        self.rule.evaluate([PERSON_IN_ZONE], now=0.0)
        self.rule.evaluate([], now=1.0)
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=2.0))
        event = self.rule.evaluate([PERSON_IN_ZONE], now=5.0)
        self.assertIsNotNone(event)

    def test_cooldown_suppresses_rapid_fire(self):
        self.rule.evaluate([PERSON_IN_ZONE], now=0.0)
        first = self.rule.evaluate([PERSON_IN_ZONE], now=3.0)
        self.assertIsNotNone(first)
        self.assertIsNone(self.rule.evaluate([PERSON_IN_ZONE], now=20.0))
        second = self.rule.evaluate([PERSON_IN_ZONE], now=63.0)
        self.assertIsNotNone(second)

    def test_empty_geofence_means_anywhere(self):
        rule = IntrusionRule(night_window_enabled=False, required_seconds=0.0)
        event = rule.evaluate([PERSON_OUTSIDE_ZONE], now=1.0)
        self.assertIsNotNone(event)


class DetectClassFilterTests(unittest.TestCase):
    def setUp(self):
        self.rule = IntrusionRule(
            geofence_points=SQUARE,
            detect_classes=("PERSON",),
            night_window_enabled=False,
            required_seconds=0.0,
        )

    def test_person_only_triggers(self):
        self.assertIsNotNone(self.rule.evaluate([PERSON_IN_ZONE], now=1.0))

    def test_weapon_ignored_when_not_configured(self):
        self.assertIsNone(self.rule.evaluate([WEAPON_IN_ZONE], now=1.0))

    def test_weapon_configured_raises_weapon_threat(self):
        rule = IntrusionRule(
            geofence_points=SQUARE,
            detect_classes=("PERSON", "WEAPON"),
            night_window_enabled=False,
            required_seconds=0.0,
        )
        event = rule.evaluate([WEAPON_IN_ZONE], now=1.0)
        self.assertIsNotNone(event)
        self.assertEqual(event.event_type, "WEAPON_THREAT")


class LineCrossingRuleTests(unittest.TestCase):
    LINE = [(0.0, 5.0), (10.0, 5.0)]

    def _rule(self, required_seconds=3.0):
        return IntrusionRule(
            mode="line",
            line_points=self.LINE,
            night_window_enabled=False,
            required_seconds=required_seconds,
            cooldown_seconds=60.0,
        )

    def test_no_cross_no_event(self):
        rule = self._rule()
        self.assertIsNone(rule.evaluate([ABOVE_LINE], now=0.0))
        self.assertIsNone(rule.evaluate([ABOVE_LINE], now=1.0))
        self.assertIsNone(rule.evaluate([ABOVE_LINE], now=4.0))

    def test_cross_fires_after_debounce(self):
        rule = self._rule()
        rule.evaluate([ABOVE_LINE], now=0.0)
        self.assertIsNone(rule.evaluate([BELOW_LINE], now=1.0))  # crossed at t=1
        self.assertIsNone(rule.evaluate([BELOW_LINE], now=2.5))   # still debouncing
        event = rule.evaluate([BELOW_LINE], now=4.0)
        self.assertIsNotNone(event)
        self.assertEqual(event.event_type, "INTRUSION")

    def test_person_leaving_resets_crossing(self):
        rule = self._rule()
        rule.evaluate([ABOVE_LINE], now=0.0)
        rule.evaluate([BELOW_LINE], now=1.0)
        rule.evaluate([], now=2.0)
        self.assertIsNone(rule.evaluate([BELOW_LINE], now=3.0))
        self.assertIsNone(rule.evaluate([BELOW_LINE], now=5.0))

    def test_cooldown_suppresses_repeated_crossings(self):
        rule = self._rule()
        rule.evaluate([ABOVE_LINE], now=0.0)
        rule.evaluate([BELOW_LINE], now=1.0)  # cross detected at t=1
        first = rule.evaluate([BELOW_LINE], now=4.0)  # debounce elapsed -> fires
        self.assertIsNotNone(first)
        rule.evaluate([ABOVE_LINE], now=20.0)  # crossed back
        self.assertIsNone(rule.evaluate([BELOW_LINE], now=21.0))  # cooldown active
        second = rule.evaluate([BELOW_LINE], now=80.0)
        self.assertIsNotNone(second)


class NightWindowRuleTests(unittest.TestCase):
    def test_blocks_alert_outside_window(self):
        rule = IntrusionRule(
            geofence_points=SQUARE,
            night_window_enabled=True,
            night_start="21:00",
            night_end="06:00",
            required_seconds=0.0,
        )
        self.assertIsNone(rule.evaluate([PERSON_IN_ZONE], now=1.0, hour=14))

    def test_allows_alert_inside_window(self):
        rule = IntrusionRule(
            geofence_points=SQUARE,
            night_window_enabled=True,
            night_start="21:00",
            night_end="06:00",
            required_seconds=0.0,
        )
        self.assertIsNotNone(rule.evaluate([PERSON_IN_ZONE], now=1.0, hour=2))

    def test_disabled_window_always_alerts(self):
        rule = IntrusionRule(
            geofence_points=SQUARE,
            night_window_enabled=False,
            required_seconds=0.0,
        )
        self.assertIsNotNone(rule.evaluate([PERSON_IN_ZONE], now=1.0, hour=14))


if __name__ == "__main__":
    unittest.main()
