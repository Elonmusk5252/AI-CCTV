import abc
from dataclasses import dataclass
from typing import Any, Dict, List

import numpy as np

PERSON_TYPE = "PERSON"
WEAPON_TYPE = "WEAPON"
FIRE_TYPE = "FIRE"
SMOKE_TYPE = "SMOKE"


@dataclass
class Detection:
    type: str
    confidence: float
    bbox: List[float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "confidence": self.confidence,
            "bbox": list(self.bbox),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Detection":
        return cls(
            type=str(data["type"]),
            confidence=float(data["confidence"]),
            bbox=[float(value) for value in data["bbox"]],
        )


class Detector(abc.ABC):
    @abc.abstractmethod
    def detect(self, frame: np.ndarray) -> List[Detection]:
        raise NotImplementedError

    def detect_hazard(self, frame: np.ndarray) -> List[Detection]:
        """Fire/smoke detections, run on its own cadence by the pipeline.

        Optional hook: plain detectors return nothing; ThreatDetector drives a
        dedicated fire/smoke model here. Returning [] is the default.
        """
        return []
