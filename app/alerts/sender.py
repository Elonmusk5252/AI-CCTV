import abc
import logging
from datetime import datetime

from app.events.event import SecurityEvent

logger = logging.getLogger(__name__)


def build_alert_message(event: SecurityEvent) -> str:
    """Human-readable WhatsApp message for a security event."""
    timestamp = datetime.fromtimestamp(event.timestamp).strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "NIGHTWATCH ALERT",
        f"Type: {event.event_type}",
        f"Severity: {event.severity}",
        f"Time: {timestamp}",
        f"Camera: {event.camera_id}",
    ]
    if event.message:
        lines.append(event.message)
    if event.evidence_path:
        lines.append(f"Snapshot: {event.evidence_path}")
    return "\n".join(lines)


class AlertSender(abc.ABC):
    @abc.abstractmethod
    def send(self, event: SecurityEvent) -> None:
        raise NotImplementedError


class LogAlertSender(AlertSender):
    def send(self, event: SecurityEvent) -> None:
        logger.warning("ALERT [%s] %s", event.severity, event.message)


class WhatsAppWebAlertSender(AlertSender):
    """Sends alerts over free WhatsApp Web automation (pywhatkit).

    Requires WhatsApp Web to be logged in on the machine's default browser.
    Kept for interface compatibility; actual sending is handled by
    send_alert() which falls back to log since pywhatkit was cut.
    """

    def __init__(self, recipient_number: str, wait_time: int = 20, close_time: int = 10) -> None:
        self.recipient_number = self._normalize_number(recipient_number)
        self.wait_time = wait_time
        self.close_time = close_time

    @staticmethod
    def _normalize_number(number: str) -> str:
        digits = "".join(char for char in number if char.isdigit())
        if not digits or len(digits) < 10:
            raise ValueError(f"Invalid WhatsApp number: {number!r}")
        return digits

    def send(self, event: SecurityEvent) -> None:
        # pywhatkit was cut from this build; fall back to log
        logger.warning("WhatsApp Web alert channel selected but pywhatkit "
                       "was cut from this build - falling back to log")
        logger.warning("ALERT [%s] %s", event.severity, event.message)


def send_alert(event: SecurityEvent, channel: str = "log",
               recipient_number: str = "", wait_time: int = 20,
               close_time: int = 10, phone_number_id: str = "",
               access_token: str = "", template_name: str = "",
               template_language: str = "en") -> None:
    """Send an alert over the specified channel.

    Replaces the AlertSender ABC / build_sender() factory with a simple
    dispatch function. Supported channels: "log" (default), "whatsapp_cloud".
    The "whatsapp" channel falls back to log since pywhatkit was cut.
    """
    message = build_alert_message(event)

    if channel == "whatsapp_cloud":
        from app.alerts.whatsapp_cloud import WhatsAppCloudAlertSender

        sender = WhatsAppCloudAlertSender(
            phone_number_id=phone_number_id,
            access_token=access_token,
            template_name=template_name,
            to_number=recipient_number,
            template_language=template_language,
        )
        sender.send(event)
        logger.info("Alert sent for %s via whatsapp_cloud", event.event_id)
    elif channel == "whatsapp":
        # pywhatkit/web WhatsApp route cut from build; fall back to log
        logger.warning("WhatsApp Web channel selected but pywhatkit was "
                       "cut from this build - falling back to log")
        logger.warning("ALERT [%s] %s", event.severity, event.message)
    else:
        # default: log
        logger.warning("ALERT [%s] %s", event.severity, event.message)


# build_sender() kept for backward-compat; delegates to send_alert
def build_sender(
    channel: str,
    recipient_number: str = "",
    wait_time: int = 20,
    close_time: int = 10,
    phone_number_id: str = "",
    access_token: str = "",
    template_name: str = "",
    template_language: str = "en",
) -> AlertSender:
    """Backward-compat factory; returns a sender instance for the channel.

    Note: The 'whatsapp' channel returns LogAlertSender even though pywhatkit
    was cut - callers should use send_alert(event, channel=...) for the new API.
    """
    if channel == "whatsapp_cloud":
        from app.alerts.whatsapp_cloud import WhatsAppCloudAlertSender

        return WhatsAppCloudAlertSender(
            phone_number_id=phone_number_id,
            access_token=access_token,
            template_name=template_name,
            to_number=recipient_number,
            template_language=template_language,
        )
    if channel == "whatsapp":
        return LogAlertSender()
    return LogAlertSender()