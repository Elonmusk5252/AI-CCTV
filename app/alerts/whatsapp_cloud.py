import logging
from typing import Optional

import requests

from app.alerts.sender import AlertSender, build_alert_message
from app.events.event import SecurityEvent

logger = logging.getLogger(__name__)

GRAPH_BASE = "https://graph.facebook.com"


class WhatsAppCloudAlertSender(AlertSender):
    """Sends alerts via the paid Meta WhatsApp Cloud API.

    Business-initiated WhatsApp messages must use a pre-approved message
    template. The template needs one body variable, which receives the full
    alert text (see build_alert_message). Set it up once in the Meta business
    account linked to the phone number id.
    """

    def __init__(
        self,
        phone_number_id: str,
        access_token: str,
        template_name: str,
        to_number: str,
        template_language: str = "en",
        api_version: str = "v21.0",
        timeout_sec: int = 15,
        retries: int = 2,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.phone_number_id = self._require(phone_number_id, "phone_number_id")
        self.access_token = self._require(access_token, "access_token")
        self.template_name = self._require(template_name, "template_name")
        self.to_number = self._normalize_number(to_number)
        self.template_language = template_language
        self.api_version = api_version
        self.timeout_sec = timeout_sec
        self.retries = retries
        self.session = session if session is not None else requests.Session()

    @staticmethod
    def _require(value: str, name: str) -> str:
        if not value:
            raise ValueError(f"Missing WhatsApp Cloud {name}")
        return value

    @staticmethod
    def _normalize_number(number: str) -> str:
        digits = "".join(char for char in number if char.isdigit())
        if not digits or len(digits) < 10:
            raise ValueError(f"Invalid WhatsApp number: {number!r}")
        return digits

    def _url(self) -> str:
        return f"{GRAPH_BASE}/{self.api_version}/{self.phone_number_id}/messages"

    def _payload(self, event: SecurityEvent) -> dict:
        return {
            "messaging_product": "whatsapp",
            "to": self.to_number,
            "type": "template",
            "template": {
                "name": self.template_name,
                "language": {"code": self.template_language},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": build_alert_message(event)}],
                    }
                ],
            },
        }

    def send(self, event: SecurityEvent) -> None:
        url = self._url()
        payload = self._payload(event)
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        last_error: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                response = self.session.post(url, json=payload, headers=headers, timeout=self.timeout_sec)
            except requests.RequestException as error:
                last_error = error
                logger.warning("WhatsApp Cloud send attempt %d failed: %s", attempt + 1, error)
                continue
            if response.status_code in (200, 201):
                logger.info("WhatsApp Cloud alert sent for %s", event.event_id)
                return
            last_error = RuntimeError(
                f"WhatsApp Cloud API returned HTTP {response.status_code}: {response.text[:200]}"
            )
            logger.warning("WhatsApp Cloud send attempt %d failed: %s", attempt + 1, last_error)
        raise RuntimeError(f"WhatsApp Cloud alert failed: {last_error}")
