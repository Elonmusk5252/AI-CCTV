import unittest
from datetime import datetime

import requests

from app.alerts.sender import build_sender
from app.alerts.whatsapp_cloud import WhatsAppCloudAlertSender, build_alert_message
from app.events.event import INTRUSION, SecurityEvent

PHONE_ID = "123456789012345"
TOKEN = "token-abc"
TEMPLATE = "nightwatch_alert"
NUMBER = "+919876543210"


def _event() -> SecurityEvent:
    return SecurityEvent(
        event_type=INTRUSION,
        camera_id="camera-0",
        timestamp=datetime(2026, 8, 5, 12, 0, 0).timestamp(),
        severity="MEDIUM",
        message="INTRUSION detected by camera camera-0",
        evidence_path="data/snapshots/intrusion.jpg",
    )


class _FakeResponse:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


class _FakeSession:
    def __init__(self, responses) -> None:
        self._responses = list(responses)
        self.calls = []

    def post(self, url: str, json: dict, headers: dict, timeout: int) -> object:
        self.calls.append((url, json, headers, timeout))
        if not self._responses:
            raise requests.exceptions.ConnectionError("no more responses")
        response = self._responses.pop(0)
        if callable(response):
            return response()
        return response


class CloudSenderTests(unittest.TestCase):
    def _sender(self, session) -> WhatsAppCloudAlertSender:
        return WhatsAppCloudAlertSender(
            phone_number_id=PHONE_ID,
            access_token=TOKEN,
            template_name=TEMPLATE,
            to_number=NUMBER,
            session=session,
        )

    def test_payload_uses_template_with_alert_text(self) -> None:
        sender = self._sender(_FakeSession([]))
        payload = sender._payload(_event())
        self.assertEqual(payload["messaging_product"], "whatsapp")
        self.assertEqual(payload["to"], "919876543210")
        self.assertEqual(payload["type"], "template")
        self.assertEqual(payload["template"]["name"], TEMPLATE)
        text = payload["template"]["components"][0]["parameters"][0]["text"]
        self.assertIn("NIGHTWATCH ALERT", text)

    def test_send_success(self) -> None:
        session = _FakeSession([_FakeResponse(200)])
        sender = self._sender(session)
        sender.send(_event())
        self.assertEqual(len(session.calls), 1)
        self.assertIn(f"/{PHONE_ID}/messages", session.calls[0][0])
        self.assertEqual(session.calls[0][2]["Authorization"], f"Bearer {TOKEN}")

    def test_send_retries_then_succeeds(self) -> None:
        session = _FakeSession([_FakeResponse(500, "boom"), _FakeResponse(201)])
        sender = self._sender(session)
        sender.send(_event())
        self.assertEqual(len(session.calls), 2)

    def test_send_raises_after_all_retries(self) -> None:
        session = _FakeSession([_FakeResponse(500, "boom"), _FakeResponse(500, "boom"), _FakeResponse(500, "boom")])
        sender = self._sender(session)
        with self.assertRaises(RuntimeError):
            sender.send(_event())

    def test_network_error_raises(self) -> None:
        session = _FakeSession([])
        sender = self._sender(session)
        with self.assertRaises(RuntimeError):
            sender.send(_event())

    def test_missing_credentials_rejected(self) -> None:
        with self.assertRaises(ValueError):
            WhatsAppCloudAlertSender("", TOKEN, TEMPLATE, NUMBER)
        with self.assertRaises(ValueError):
            WhatsAppCloudAlertSender(PHONE_ID, "", TEMPLATE, NUMBER)
        with self.assertRaises(ValueError):
            WhatsAppCloudAlertSender(PHONE_ID, TOKEN, "", NUMBER)
        with self.assertRaises(ValueError):
            WhatsAppCloudAlertSender(PHONE_ID, TOKEN, TEMPLATE, "123")

    def test_build_sender_picks_cloud_channel(self) -> None:
        sender = build_sender(
            "whatsapp_cloud",
            NUMBER,
            phone_number_id=PHONE_ID,
            access_token=TOKEN,
            template_name=TEMPLATE,
        )
        self.assertIsInstance(sender, WhatsAppCloudAlertSender)

    def test_alert_message_reused_by_cloud_sender(self) -> None:
        self.assertIn("NIGHTWATCH ALERT", build_alert_message(_event()))


if __name__ == "__main__":
    unittest.main()
