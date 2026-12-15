import time
import unittest

from app.events.event import FIRE, SMOKE, SecurityEvent
from app.rules.crossing_counter import CrossingCounter
from app.rules.fire_smoke_rule import FireSmokeRule
from app.rules.loitering_rule import LoiteringRule
from app.rules.tracker import IoUTracker
from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE, Detection


def make_detection(object_type, x1, y1, x2, y2, confidence=0.9):
    return Detection(
        type=object_type, confidence=confidence, bbox=[x1, y1, x2, y2]
    )


class IoUTrackerTests(unittest.TestCase):
    def test_associates_same_object_to_same_track(self):
        tracker = IoUTracker()
        ids1 = tracker.update([[10, 10, 50, 50]], now=1.0)
        ids2 = tracker.update([[11, 11, 51, 51]], now=1.1)
        self.assertEqual(ids1, ids2)

    def test_new_object_gets_new_track(self):
        tracker = IoUTracker()
        first = tracker.update([[10, 10, 50, 50]], now=1.0)
        second = tracker.update([[200, 200, 250, 250]], now=1.1)
        self.assertNotEqual(first, second)

    def test_drops_stale_tracks(self):
        tracker = IoUTracker(max_age_sec=1.0)
        tracker.update([[10, 10, 50, 50]], now=1.0)
        tracker.update([], now=2.5)
        self.assertEqual(tracker.tracks, {})

    def test_track_carries_dwell_time(self):
        tracker = IoUTracker()
        ids = tracker.update([[10, 10, 50, 50]], now=1.0)
        tracker.update([[10, 10, 50, 50]], now=3.0)
        track = tracker.tracks[ids[0]]
        self.assertEqual(track.first_seen, 1.0)
        self.assertEqual(track.last_seen, 3.0)

    def test_rejects_missing_now(self):
        tracker = IoUTracker()
        with self.assertRaises(ValueError):
            tracker.update([[10, 10, 50, 50]], now=None)

    def test_reset_clears_tracks(self):
        tracker = IoUTracker()
        tracker.update([[10, 10, 50, 50]], now=1.0)
        tracker.reset()
        self.assertEqual(tracker.tracks, {})


class FireSmokeRuleTests(unittest.TestCase):
    def test_returns_none_without_fire_smoke(self):
        rule = FireSmokeRule(required_seconds=0.0, camera_id="cam")
        result = rule.evaluate([make_detection(PERSON_TYPE, 0, 0, 10, 10)], now=1.0)
        self.assertIsNone(result)

    def test_fire_alert_after_required_seconds(self):
        rule = FireSmokeRule(required_seconds=2.0, cooldown_seconds=60.0, camera_id="cam")
        fire = [make_detection(FIRE_TYPE, 0, 0, 10, 10)]
        self.assertIsNone(rule.evaluate(fire, now=1.0))
        self.assertIsNone(rule.evaluate(fire, now=2.5))
        event = rule.evaluate(fire, now=3.5)
        self.assertIsInstance(event, SecurityEvent)
        self.assertEqual(event.event_type, FIRE)
        self.assertEqual(event.severity, "HIGH")
        self.assertEqual(event.camera_id, "cam")

    def test_smoke_alert(self):
        rule = FireSmokeRule(required_seconds=0.0, cooldown_seconds=60.0, camera_id="cam")
        smoke = [make_detection(SMOKE_TYPE, 0, 0, 10, 10)]
        event = rule.evaluate(smoke, now=1.0)
        self.assertEqual(event.event_type, SMOKE)

    def test_interruption_resets_threat_timer(self):
        rule = FireSmokeRule(required_seconds=2.0, cooldown_seconds=60.0, camera_id="cam")
        fire = [make_detection(FIRE_TYPE, 0, 0, 10, 10)]
        self.assertIsNone(rule.evaluate(fire, now=1.0))
        self.assertIsNone(rule.evaluate([], now=1.5))
        self.assertIsNone(rule.evaluate(fire, now=2.0))
        event = rule.evaluate(fire, now=4.5)
        self.assertEqual(event.event_type, FIRE)

    def test_cooldown_suppresses_repeat_alerts(self):
        rule = FireSmokeRule(required_seconds=0.0, cooldown_seconds=60.0, camera_id="cam")
        fire = [make_detection(FIRE_TYPE, 0, 0, 10, 10)]
        self.assertIsNotNone(rule.evaluate(fire, now=1.0))
        self.assertIsNone(rule.evaluate(fire, now=2.0))
        self.assertIsNotNone(rule.evaluate(fire, now=62.0))

    def test_reset_clears_state(self):
        rule = FireSmokeRule(required_seconds=0.0, cooldown_seconds=60.0, camera_id="cam")
        fire = [make_detection(FIRE_TYPE, 0, 0, 10, 10)]
        rule.evaluate(fire, now=1.0)
        rule.reset()
        self.assertIsNotNone(rule.evaluate(fire, now=2.0))


class CrossingCounterTests(unittest.TestCase):
    LINE = [(0.0, 50.0), (100.0, 50.0)]

    def test_crossing_entered_detected(self):
        counter = CrossingCounter(self.LINE, camera_id="cam")
        below = [make_detection(PERSON_TYPE, 10, 45, 20, 65)]
        above = [make_detection(PERSON_TYPE, 10, 35, 20, 55)]
        counter.update(below, now=1.0)
        counter.update(above, now=1.1)
        self.assertEqual(counter.entered, 1)
        self.assertEqual(counter.exited, 0)

    def test_crossing_exited_detected(self):
        counter = CrossingCounter(self.LINE, camera_id="cam")
        above = [make_detection(PERSON_TYPE, 10, 35, 20, 55)]
        below = [make_detection(PERSON_TYPE, 10, 45, 20, 65)]
        counter.update(above, now=1.0)
        counter.update(below, now=1.1)
        self.assertEqual(counter.exited, 1)
        self.assertEqual(counter.entered, 0)

    def test_no_line_means_no_counting(self):
        counter = CrossingCounter([], camera_id="cam")
        counter.update(
            [make_detection(PERSON_TYPE, 10, 45, 20, 65)], now=1.0
        )
        counter.update(
            [make_detection(PERSON_TYPE, 10, 35, 20, 55)], now=1.1
        )
        self.assertEqual(counter.crossings, 0)

    def test_reset_clears_counters(self):
        counter = CrossingCounter(self.LINE, camera_id="cam")
        counter.update(
            [make_detection(PERSON_TYPE, 10, 45, 20, 65)], now=1.0
        )
        counter.update(
            [make_detection(PERSON_TYPE, 10, 35, 20, 55)], now=1.1
        )
        self.assertEqual(counter.crossings, 1)
        counter.reset()
        self.assertEqual(counter.crossings, 0)


class LoiteringRuleTests(unittest.TestCase):
    def test_loitering_event_after_loiter_seconds(self):
        rule = LoiteringRule(
            territory_points=[(0, 0), (100, 0), (100, 100), (0, 100)],
            territory_mode="area",
            loiter_seconds=10.0,
            cooldown_seconds=120.0,
            camera_id="cam",
        )
        inside = [make_detection(PERSON_TYPE, 10, 10, 20, 20)]
        self.assertIsNone(rule.evaluate(inside, now=1.0))
        self.assertIsNone(rule.evaluate(inside, now=5.0))
        event = rule.evaluate(inside, now=11.0)
        self.assertIsInstance(event, SecurityEvent)
        self.assertEqual(event.event_type, "LOITERING")
        self.assertEqual(event.severity, "LOW")

    def test_person_outside_area_never_loiters(self):
        rule = LoiteringRule(
            territory_points=[(0, 0), (100, 0), (100, 100), (0, 100)],
            territory_mode="area",
            loiter_seconds=1.0,
            camera_id="cam",
        )
        outside = [make_detection(PERSON_TYPE, 200, 200, 210, 210)]
        self.assertIsNone(rule.evaluate(outside, now=1.0))
        self.assertIsNone(rule.evaluate(outside, now=5.0))

    def test_weapon_only_never_loiters(self):
        rule = LoiteringRule(loiter_seconds=1.0, camera_id="cam")
        weapon = [make_detection(WEAPON_TYPE, 10, 10, 20, 20)]
        self.assertIsNone(rule.evaluate(weapon, now=1.0))
        self.assertIsNone(rule.evaluate(weapon, now=5.0))

    def test_reset_clears_dwell(self):
        rule = LoiteringRule(loiter_seconds=1.0, camera_id="cam")
        inside = [make_detection(PERSON_TYPE, 10, 10, 20, 20)]
        rule.reset()
        self.assertIsNone(rule.evaluate(inside, now=1.0))
        rule.reset()
        self.assertIsNone(rule.evaluate(inside, now=2.0))


if __name__ == "__main__":
    unittest.main()
