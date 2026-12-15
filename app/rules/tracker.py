import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.vision.geometry import intersection_over_union

logger = logging.getLogger(__name__)

DEFAULT_IOU_THRESHOLD = 0.25
DEFAULT_MAX_AGE_SEC = 5.0


@dataclass
class Track:
    """A single tracked object across frames (lightweight IoU tracking)."""

    track_id: int
    bbox: List[float]
    first_seen: float
    last_seen: float
    missed_frames: int = 0


class IoUTracker:
    """Assigns stable ids to detections frame-over-frame using max IoU.

    Pure helper for loitering / crossing logic. Not a full MOT tracker; a
    detection simply re-associates to the most-overlapping track. Tracks that
    disappear for `max_age_sec` are dropped.
    """

    def __init__(
        self,
        iou_threshold: float = DEFAULT_IOU_THRESHOLD,
        max_age_sec: float = DEFAULT_MAX_AGE_SEC,
    ) -> None:
        self.iou_threshold = iou_threshold
        self.max_age_sec = max_age_sec
        self._tracks: Dict[int, Track] = {}
        self._next_id = 1

    @property
    def tracks(self) -> Dict[int, Track]:
        return dict(self._tracks)

    def update(self, bboxes: List[List[float]], now: float) -> List[int]:
        """Feeds this frame's bboxes (in order); returns matching track ids.

        A bbox with no overlapping track spawns a new track. Returns one id per
        input bbox (same order), so callers can pair bbox <-> track.
        """
        if now is None:
            raise ValueError("now must be a monotonic timestamp")

        ids: List[int] = []
        unmatched_tracks = set(self._tracks)

        for bbox in bboxes:
            best_id = -1
            best_iou = self.iou_threshold
            for track_id in unmatched_tracks:
                iou = intersection_over_union(bbox, self._tracks[track_id].bbox)
                if iou > best_iou:
                    best_iou = iou
                    best_id = track_id

            if best_id == -1:
                best_id = self._next_id
                self._next_id += 1
                self._tracks[best_id] = Track(
                    track_id=best_id,
                    bbox=list(bbox),
                    first_seen=now,
                    last_seen=now,
                )
            else:
                unmatched_tracks.discard(best_id)
                self._tracks[best_id].bbox = list(bbox)
                self._tracks[best_id].last_seen = now
                self._tracks[best_id].missed_frames = 0

            ids.append(best_id)

        for track_id in list(unmatched_tracks):
            self._tracks[track_id].missed_frames += 1

        for track_id in list(self._tracks):
            if now - self._tracks[track_id].last_seen > self.max_age_sec:
                del self._tracks[track_id]

        return ids

    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 1
