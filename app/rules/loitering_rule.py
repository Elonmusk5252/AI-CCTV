import logging
import time
from typing import List, Optional, Sequence, Tuple

from app.events.event import LOITERING, SecurityEvent
from app.rules.tracker import IoUTracker
from app.vision.detector import PERSON_TYPE, Detection
from app.vision.geometry import bounding_box_center, point_in_polygon

logger = logging.getLogger(__name__)


class LoiteringRule:
    """Raises a LOITERING event when a person stays inside the territory too long.

    Uses the IoU tracker to measure per-person dwell time. In `area` mode a
    person must keep their center inside the polygon; in `none`/`line` mode any
    present person is eligible (line mode has no inside region).
    """

    def __init__(
        self,
        territory_points: Sequence[Tuple[float, float]] = (),
        territory_mode: str = "none",
        loiter_seconds: float = 30.0,
        cooldown_seconds: float = 120.0,
        camera_id: str = "camera-0",
        max_age_sec: float = 5.0,
    ) -> None:
        self.territory_points = list(territory_points)
        self.territory_mode = territory_mode
        self.loiter_seconds = loiter_seconds
        self.cooldown_seconds = cooldown_seconds
        self.camera_id = camera_id
        self._tracker = IoUTracker(max_age_sec=max_age_sec)
        self._dwell_start: dict = {}
        self._last_alert: Optional[float] = None

    def _inside(self, bbox: List[float]) -> bool:
        if self.territory_mode == "area" and len(self.territory_points) >= 3:
            return point_in_polygon(bounding_box_center(bbox), self.territory_points)
        return True

    def evaluate(
        self,
        detections: List[Detection],
        now: Optional[float] = None,
    ) -> Optional[SecurityEvent]:
        """Feeds detections; returns a LOITERING event once a person lingers."""
        if now is None:
            now = time.monotonic()

        person_bboxes = [
            detection.bbox for detection in detections if detection.type == PERSON_TYPE
        ]

        if not person_bboxes:
            self._tracker.update([], now)
            self._dwell_start = {}
            return None

        track_ids = self._tracker.update(person_bboxes, now)

        for bbox, track_id in zip(person_bboxes, track_ids):
            if not self._inside(bbox):
                self._dwell_start.pop(track_id, None)
                continue

            if track_id not in self._dwell_start:
                self._dwell_start[track_id] = now

        event = None
        for track_id, start in list(self._dwell_start.items()):
            if now - start < self.loiter_seconds:
                continue
            if self._last_alert is not None and now - self._last_alert < self.cooldown_seconds:
                continue

            self._last_alert = now
            event = SecurityEvent(
                event_type=LOITERING,
                camera_id=self.camera_id,
                timestamp=time.time(),
                severity=SecurityEvent.severity_for(LOITERING),
                message=f"{LOITERING} detected by camera {self.camera_id}",
            )
            logger.info("Event created: %s", event.to_dict())
            break

        return event

    def reset(self) -> None:
        self._tracker.reset()
        self._dwell_start = {}
        self._last_alert = None
