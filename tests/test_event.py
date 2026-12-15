import unittest

from app.events.event import INTRUSION, WEAPON_THREAT, SecurityEvent


class SecurityEventTests(unittest.TestCase):
    def test_to_dict_roundtrip(self):
        event = SecurityEvent(
            event_type=INTRUSION,
            camera_id="cam-1",
            timestamp=123.0,
            severity="MEDIUM",
            confidence=0.9,
        )
        data = event.to_dict()
        self.assertEqual(data["event_type"], INTRUSION)
        self.assertEqual(data["camera_id"], "cam-1")
        self.assertEqual(data["timestamp"], 123.0)

        restored = SecurityEvent.from_dict(data)
        self.assertEqual(restored, event)

    def test_severity_for_intrusion(self):
        self.assertEqual(SecurityEvent.severity_for(INTRUSION), "MEDIUM")

    def test_severity_for_weapon(self):
        self.assertEqual(SecurityEvent.severity_for(WEAPON_THREAT), "HIGH")

    def test_event_id_is_unique_by_default(self):
        first = SecurityEvent(event_type=INTRUSION, camera_id="cam", timestamp=1.0)
        second = SecurityEvent(event_type=INTRUSION, camera_id="cam", timestamp=1.0)
        self.assertNotEqual(first.event_id, second.event_id)


if __name__ == "__main__":
    unittest.main()
