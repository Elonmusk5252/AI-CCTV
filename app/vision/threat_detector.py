import logging
from typing import List, Optional, Tuple

import numpy as np

from app.vision.detector import (
    FIRE_TYPE,
    PERSON_TYPE,
    SMOKE_TYPE,
    WEAPON_TYPE,
    Detection,
    Detector,
)
from app.vision.geometry import intersection_over_union

logger = logging.getLogger(__name__)

# Fire/smoke class map for an RF-DETR fine-tune: 0 -> fire, 1 -> smoke.
HAZARD_CLASS_MAP: dict = {0: FIRE_TYPE, 1: SMOKE_TYPE}


def crop_with_margin(
    frame: np.ndarray, bbox: List[float], margin_scale: float = 0.3
) -> Tuple[Optional[np.ndarray], Optional[Tuple[int, int]]]:
    """Returns a frame crop around `bbox` and its top-left offset.

    The crop is expanded by `margin_scale` of the box size so small weapons
    near the person's hands stay inside. Returns (None, None) when the crop
    would be degenerate.
    """
    if frame is None or frame.size == 0:
        return None, None
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = map(float, bbox)
    box_width = max(x2 - x1, 1.0)
    box_height = max(y2 - y1, 1.0)
    margin_x = box_width * margin_scale
    margin_y = box_height * margin_scale

    cx1 = max(0, int(x1 - margin_x))
    cy1 = max(0, int(y1 - margin_y))
    cx2 = min(width, int(x2 + margin_x))
    cy2 = min(height, int(y2 + margin_y))
    if cx2 - cx1 < 2 or cy2 - cy1 < 2:
        return None, None

    return frame[cy1:cy2, cx1:cx2], (cx1, cy1)


class ThreatDetector(Detector):
    """The full AI threat stack behind one `Detector` interface.

    - Model A: person + weapon (RF-DETR fine-tuned on CCTV weapon data).
    - Weapon refine: when persons are present but no weapon is found, re-run the
      weapon detector on upscaled person crops. Small objects (a gun in a hand)
      are far easier to catch at higher resolution (~10x mAP improvement).
    - Model B: fire + smoke (RF-DETR fine-tuned on fire/smoke data), driven via
      `detect_hazard` so the pipeline can run it on a slower cadence.
    """

    def __init__(
        self,
        person_weapon: Detector,
        hazard: Optional[Detector] = None,
        weapon_refine_enabled: bool = True,
        refine_margin_scale: float = 0.3,
        refine_confidence_threshold: float = 0.6,
        max_refine_boxes: int = 8,
    ) -> None:
        self.person_weapon = person_weapon
        self.hazard = hazard
        self.weapon_refine_enabled = weapon_refine_enabled
        self.refine_margin_scale = refine_margin_scale
        self.refine_confidence_threshold = refine_confidence_threshold
        self.max_refine_boxes = max_refine_boxes

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """Person + weapon, with weapon-refine applied when enabled."""
        if frame is None or frame.size == 0:
            raise ValueError("Frame is empty")

        detections = list(self.person_weapon.detect(frame))
        if self.weapon_refine_enabled:
            detections.extend(self._refine(frame, detections))
        return detections

    def detect_hazard(self, frame: np.ndarray) -> List[Detection]:
        """Fire + smoke detections ([] when no hazard model is configured)."""
        if frame is None or frame.size == 0:
            raise ValueError("Frame is empty")
        if self.hazard is None:
            return []
        return list(self.hazard.detect_hazard(frame))

    def _refine(self, frame: np.ndarray, detections: List[Detection]) -> List[Detection]:
        persons = [d for d in detections if d.type == PERSON_TYPE]
        if not persons:
            return []
        if any(d.type == WEAPON_TYPE for d in detections):
            return []

        frame_h, frame_w = frame.shape[:2]
        refined: List[Detection] = []
        seen: List[List[float]] = []

        for person in persons[: self.max_refine_boxes]:
            crop, offset = crop_with_margin(frame, person.bbox, self.refine_margin_scale)
            if crop is None or offset is None:
                continue

            try:
                crop_detections = self.person_weapon.detect(crop)
            except Exception as error:
                logger.warning("Weapon refine crop failed (%s); skipping", error)
                continue

            offset_x, offset_y = offset
            for candidate in crop_detections:
                if candidate.type != WEAPON_TYPE:
                    continue
                if candidate.confidence < self.refine_confidence_threshold:
                    continue
                x1, y1, x2, y2 = candidate.bbox
                bbox = [
                    min(max(x1 + offset_x, 0.0), float(frame_w)),
                    min(max(y1 + offset_y, 0.0), float(frame_h)),
                    min(max(x2 + offset_x, 0.0), float(frame_w)),
                    min(max(y2 + offset_y, 0.0), float(frame_h)),
                ]
                if bbox[2] - bbox[0] <= 0 or bbox[3] - bbox[1] <= 0:
                    continue
                if any(
                    intersection_over_union(bbox, existing) > 0.5
                    for existing in seen
                ):
                    continue
                seen.append(bbox)
                refined.append(
                    Detection(
                        type=WEAPON_TYPE,
                        confidence=candidate.confidence,
                        bbox=bbox,
                    )
                )

        if refined:
            logger.info("Weapon refine found %d weapon(s) in person crops", len(refined))
        return refined
