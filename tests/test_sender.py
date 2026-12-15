import unittest
from datetime import datetime

from app.alerts.sender import WhatsAppWebAlertSender, build_alert_message
from app.events.event import INTRUSION, SecurityEvent


class AlertMessageTests(unittest.TestCase):
    def test_message_contains_core_fields(self) -> None:
        event = SecurityEvent(
            event_type=INTRUSION,
            camera_id="camera-0",
            timestamp=datetime(2026, 8, 5, 12, 0, 0).timestamp(),
            severity="MEDIUM",
            message="INTRUSION detected by camera camera-0",
            evidence_path="data/snapshots/intrusion.jpg",
        )
        message = build_alert_message(event)
        self.assertIn("INTRUSION", message)
        self.assertIn("data/snapshots/intrusion.jpg", message)
        self.assertIn("2026-08-05 12:00:00", message)


class NumberNormalizationTests(unittest.TestCase):
    def test_strips_plus_and_spaces(self) -> None:
        sender = WhatsAppWebAlertSender("+91 98765 43210")
        self.assertEqual(sender.recipient_number, "919876543210")

    def test_empty_number_rejected(self) -> None:
        with self.assertRaises(ValueError):
            WhatsAppWebAlertSender("")

    def test_too_short_number_rejected(self) -> None:
        with self.assertRaises(ValueError):
            WhatsAppWebAlertSender("12345")


if __name__ == "__main__":
    unittest.main()
