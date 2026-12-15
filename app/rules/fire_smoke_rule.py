import logging
import time
from typing import Dict, List, Optional

from app.events.event import FIRE, SMOKE, SecurityEvent
from app.vision.detector import FIRE_TYPE, SMOKE_TYPE, Detection

logger = logging.getLogger(__name__)

_FIRE_SMOKE_TYPES = (FIRE_TYPE, SMOKE_TYPE)


class FireSmokeRule:
    """Raises FIRE / SMOKE events unconditionally (safety-first).

    Unlike the intrusion rule, this never checks territory or the night window:
    a fire or smoke anywhere on a monitored camera is an alert. It has its own
    shorter debounce (`required_seconds`) and its own cooldown so a persistent
    fire re-alerts but does not spam.
    """

    def __init__(
        self,
        detect_classes: List[str] = list(_FIRE_SMOKE_TYPES),
        required_seconds: float = 2.0,
        cooldown_seconds: float = 60.0,
        camera_id: str = "camera-0",
        class_confidences: Optional[Dict[str, float]] = None,
    ) -> None:
        self.detect_classes = list(detect_classes)
        self.required_seconds = required_seconds
        self.cooldown_seconds = cooldown_seconds
        self.camera_id = camera_id
        # Per-class minimum confidence. This model fires at ~0.61 on an ordinary
        # street scene (warm-coloured objects read as fire), so each hazard class
        # needs its own floor - raised here instead of lowering the detector's
        # global threshold, which would also weaken real detections.
        self.class_confidences = {
            str(key).upper(): float(value)
            for key, value in (class_confidences or {}).items()
        }

        self._threat_since: Optional[float] = None
        self._threat_type: Optional[str] = None
        self._last_alert: Optional[float] = None

    def evaluate(
        self,
        detections: List[Detection],
        now: Optional[float] = None,
    ) -> Optional[SecurityEvent]:
        """Feeds detections; returns a FIRE/SMOKE event once it persists.

        `now` is the monotonic clock (injectable for tests).
        """
        if now is None:
            now = time.monotonic()

        active = [
            detection
            for detection in detections
            if detection.type in self.detect_classes
            and detection.confidence >= self.class_confidences.get(detection.type, 0.0)
        ]

        if not active:
            self._threat_since = None
            self._threat_type = None
            return None

        if self._threat_since is None:
            self._threat_since = now
            self._threat_type = active[0].type

        if now - self._threat_since < self.required_seconds:
            return None

        if self._last_alert is not None and now - self._last_alert < self.cooldown_seconds:
            return None

        self._last_alert = now
        self._threat_since = now

        event_type = FIRE if self._threat_type == FIRE_TYPE else SMOKE
        event = SecurityEvent(
            event_type=event_type,
            camera_id=self.camera_id,
            timestamp=time.time(),
            severity=SecurityEvent.severity_for(event_type),
            confidence=active[0].confidence,
            bbox=active[0].bbox,
            message=f"{event_type} detected by camera {self.camera_id}",
        )
        logger.info("Event created: %s", event.to_dict())
        return event

    def reset(self) -> None:
        self._threat_since = None
        self._threat_type = None
        self._last_alert = None
