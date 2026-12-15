import logging
from dataclasses import dataclass
from typing import Dict, List, Tuple

from app.rules.tracker import IoUTracker
from app.vision.detector import PERSON_TYPE, Detection
from app.vision.geometry import bounding_box_center, point_line_side

logger = logging.getLogger(__name__)


@dataclass
class CrossingEvent:
    """One recorded line crossing by a tracked person."""

    timestamp: float
    direction: str  # "entered" | "exited"
    track_id: int


class CrossingCounter:
    """Counts people crossing the drawn territory line, with direction.

    Each tracked person's bbox center is compared frame-to-frame against the
    line. When the segment between consecutive centers crosses the line, a
    crossing is counted as `entered` or `exited` depending on which side the
    person ends on (INSIDE_SIDE is treated as "inside the territory").
    """

    def __init__(
        self,
        line_points: List[Tuple[float, float]],
        camera_id: str = "camera-0",
        max_age_sec: float = 5.0,
    ) -> None:
        self.line_points = list(line_points)
        self.camera_id = camera_id
        self._tracker = IoUTracker(max_age_sec=max_age_sec)
        self._prev_center: Dict[int, Tuple[float, float]] = {}
        self.entered = 0
        self.exited = 0
        self._events: List[CrossingEvent] = []

    def _line_ready(self) -> bool:
        return len(self.line_points) >= 2

    def update(self, detections: List[Detection], now: float) -> None:
        """Feeds this frame's detections; updates entered/exited counters."""
        if not self._line_ready():
            return

        person_bboxes = [
            detection.bbox for detection in detections if detection.type == PERSON_TYPE
        ]
        if not person_bboxes:
            self._tracker.update([], now)
            self._prev_center = {}
            return

        track_ids = self._tracker.update(person_bboxes, now)
        line_a = self.line_points[0]
        line_b = self.line_points[1]
        current_center: Dict[int, Tuple[float, float]] = {}

        for bbox, track_id in zip(person_bboxes, track_ids):
            center = bounding_box_center(bbox)
            current_center[track_id] = center

            prev = self._prev_center.get(track_id)
            if prev is None:
                continue

            prev_side = point_line_side(prev, line_a, line_b)
            cur_side = point_line_side(center, line_a, line_b)
            if prev_side * cur_side < 0:
                direction = "entered" if cur_side < 0 else "exited"
                if direction == "entered":
                    self.entered += 1
                else:
                    self.exited += 1
                event = CrossingEvent(
                    timestamp=now, direction=direction, track_id=track_id
                )
                self._events.append(event)
                logger.info(
                    "Line crossing on %s: %s (track %d)",
                    self.camera_id,
                    direction,
                    track_id,
                )

        self._prev_center = current_center

    @property
    def crossings(self) -> int:
        return self.entered + self.exited

    @property
    def recent_events(self) -> List[CrossingEvent]:
        return list(self._events)

    def reset(self) -> None:
        self._tracker.reset()
        self._prev_center = {}
        self.entered = 0
        self.exited = 0
        self._events = []
