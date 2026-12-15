import logging
import time
from datetime import datetime
from typing import List, Optional, Sequence, Tuple

from app.events.event import INTRUSION, WEAPON_THREAT, SecurityEvent
from app.vision.detector import PERSON_TYPE, WEAPON_TYPE, Detection
from app.vision.geometry import bounding_box_center, crosses_line, point_in_polygon

logger = logging.getLogger(__name__)

AREA_MODE = "area"
LINE_MODE = "line"
NO_MODE = "none"


def is_within_window(hour: int, start: str, end: str) -> bool:
    """True if `hour` (0-23) falls inside the [start, end) window.

    Handles windows that wrap past midnight (e.g. 21:00 -> 06:00).
    """
    start_hour = int(start.split(":")[0])
    end_hour = int(end.split(":")[0])

    if start_hour == end_hour:
        return hour == start_hour

    if start_hour < end_hour:
        return start_hour <= hour < end_hour

    return hour >= start_hour or hour < end_hour


def current_hour() -> int:
    return datetime.now().hour


class IntrusionRule:
    def __init__(
        self,
        geofence_points: Sequence[Tuple[float, float]] = (),
        mode: str = AREA_MODE,
        line_points: Sequence[Tuple[float, float]] = (),
        detect_classes: Sequence[str] = (PERSON_TYPE, WEAPON_TYPE),
        night_window_enabled: bool = True,
        night_start: str = "21:00",
        night_end: str = "06:00",
        required_seconds: float = 3.0,
        cooldown_seconds: float = 60.0,
        camera_id: str = "camera-0",
    ) -> None:
        self.geofence_points = list(geofence_points)
        self.mode = mode
        self.line_points = list(line_points)
        self.detect_classes = list(detect_classes)
        self.night_window_enabled = night_window_enabled
        self.night_start = night_start
        self.night_end = night_end
        self.required_seconds = required_seconds
        self.cooldown_seconds = cooldown_seconds
        self.camera_id = camera_id

        self._threat_since: Optional[float] = None
        self._last_alert: Optional[float] = None
        self._prev_center: Optional[Tuple[float, float]] = None

    def _active_detections(self, detections: List[Detection]) -> List[Detection]:
        return [detection for detection in detections if detection.type in self.detect_classes]

    def _area_threat(self, detections: List[Detection]) -> Optional[Detection]:
        """Area/anywhere mode: a person whose center is inside the territory."""
        for detection in detections:
            if not self.geofence_points:
                return detection
            center = bounding_box_center(detection.bbox)
            if point_in_polygon(center, self.geofence_points):
                return detection
        return None

    def _line_threat(self, detections: List[Detection], now: float) -> Optional[Detection]:
        """Line mode: a person whose center crosses the drawn boundary line.

        The first person detection each frame is tracked. When their center
        moves across the line between two consecutive frames, a crossing is
        recorded; the shared debounce (`_threat_since`) then decides whether
        enough time has passed to raise the alert.
        """
        if not detections:
            self._prev_center = None
            self._threat_since = None
            return None

        current = bounding_box_center(detections[0].bbox)
        if self._prev_center is not None and len(self.line_points) >= 2:
            if crosses_line(self._prev_center, current, self.line_points[0], self.line_points[1]):
                self._threat_since = now
        self._prev_center = current

        if self._threat_since is None:
            return None
        return detections[0]

    def _is_threat(self, detections: List[Detection], now: float) -> Optional[Detection]:
        active = self._active_detections(detections)
        if not active:
            return None
        if self.mode == LINE_MODE and len(self.line_points) >= 2:
            return self._line_threat(active, now)
        return self._area_threat(active)

    def evaluate(
        self,
        detections: List[Detection],
        now: Optional[float] = None,
        hour: Optional[int] = None,
    ) -> Optional[SecurityEvent]:
        """Feed detections; returns a SecurityEvent once a threat persists long enough.

        - `now`: monotonic clock (injectable for tests).
        - `hour`: current wall-clock hour for the night window (injectable for tests).
        """
        if now is None:
            now = time.monotonic()
        if hour is None:
            hour = current_hour()

        threat = self._is_threat(detections, now)

        if threat is None:
            self._threat_since = None
            return None

        if self.night_window_enabled and not is_within_window(hour, self.night_start, self.night_end):
            self._threat_since = None
            return None

        if self._threat_since is None:
            self._threat_since = now

        if now - self._threat_since < self.required_seconds:
            return None

        if self._last_alert is not None and now - self._last_alert < self.cooldown_seconds:
            return None

        self._last_alert = now
        self._threat_since = now

        event_type = WEAPON_THREAT if threat.type == WEAPON_TYPE else INTRUSION
        event = SecurityEvent(
            event_type=event_type,
            camera_id=self.camera_id,
            timestamp=time.time(),
            severity=SecurityEvent.severity_for(event_type),
            confidence=threat.confidence,
            bbox=threat.bbox,
            message=f"{event_type} detected by camera {self.camera_id}",
        )
        logger.info("Event created: %s", event.to_dict())
        return event

    def reset(self) -> None:
        self._threat_since = None
        self._last_alert = None
        self._prev_center = None
