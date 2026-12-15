"""YOLO detector (person + vehicles) behind the Detector interface.

Uses ultralytics YOLO with the bundled COCO weights. COCO already covers the
classes the shop needs for the non-hazard path - person plus the vehicle
classes - so no fine-tuning is required for those.

Detection types are the uppercase COCO class names ("PERSON", "CAR", "TRUCK",
"BUS", "MOTORCYCLE", "BICYCLE") so the overlay and the rules can tell them
apart. Fire/smoke is NOT handled here: that model is a separate RF-DETR
checkpoint driven through `detect_hazard` on the ThreatDetector.
"""

import logging
import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Set

import numpy as np

from app.vision.detector import PERSON_TYPE, Detection, Detector

logger = logging.getLogger(__name__)

# COCO classes treated as "a vehicle" for the overlay/UI. Keep in sync with
# config `model.classes`; anything not listed here is still detected and drawn,
# it just is not colour-coded as a vehicle.
VEHICLE_TYPES = ("CAR", "MOTORCYCLE", "BUS", "TRUCK", "TRAIN", "BOAT")


def _resolve_weights(weights: str) -> str:
    """Finds the weights file for source runs and for a frozen exe.

    A packaged build has no CWD guarantee, so a bare filename is also looked up
    next to the executable and in PyInstaller's `_internal` folder.
    """
    path = Path(weights)
    if path.exists():
        return str(path)

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = getattr(sys, "_MEIPASS", None)
        candidates = []
        if meipass:
            candidates.append(Path(meipass) / weights)
            candidates.append(Path(meipass) / "_internal" / weights)
        candidates.append(exe_dir / weights)
        candidates.append(exe_dir / "_internal" / weights)
        for candidate in candidates:
            if candidate.exists():
                return str(candidate.resolve())

    raise RuntimeError(f"YOLO weights not found: {weights!r}")


class YOLODetector(Detector):
    """Ultralytics YOLO person + vehicle detection."""

    def __init__(
        self,
        weights: str = "yolov8n.pt",
        confidence_threshold: float = 0.5,
        classes: Optional[Sequence[str]] = None,
        imgsz: int = 640,
    ) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as error:
            raise RuntimeError(
                "ultralytics is not installed; run: pip install ultralytics"
            ) from error

        self.confidence_threshold = confidence_threshold
        self.imgsz = imgsz

        resolved = _resolve_weights(weights)
        logger.info("Loading YOLO weights %s (resolved: %s)", weights, resolved)
        # CPU-only inference for the target shop PCs; threads are capped
        # elsewhere (OMP_NUM_THREADS) so inference does not starve the UI.
        os.environ.setdefault("YOLO_VERBOSE", "false")
        self._model = YOLO(resolved)
        self._names = self._model.names

        # Empty/None means "detect everything COCO knows".
        self.classes: Optional[Set[int]] = None
        if classes:
            self.classes = self._resolve_class_ids(classes)

    def _resolve_class_ids(self, classes: Sequence[str]) -> Set[int]:
        """Maps lowercase config names ("car", "person") to COCO class ids."""
        wanted = {str(name).strip().lower() for name in classes if str(name).strip()}
        ids = {
            class_id
            for class_id, name in self._names.items()
            if str(name).strip().lower() in wanted
        }
        missing = wanted - {str(name).strip().lower() for name in self._names.values()}
        if missing:
            logger.warning(
                "Ignoring unknown model.classes entries (not COCO classes): %s",
                sorted(missing),
            )
        return ids

    def detect(self, frame: np.ndarray) -> List[Detection]:
        if frame is None or frame.size == 0:
            raise ValueError("Frame is empty")

        try:
            results = self._model.predict(
                frame,
                conf=self.confidence_threshold,
                classes=list(self.classes) if self.classes else None,
                imgsz=self.imgsz,
                verbose=False,
                device="cpu",
            )
        except Exception as error:
            logger.exception("YOLO inference failed")
            raise RuntimeError("YOLO inference failed") from error

        detections: List[Detection] = []
        if not results:
            return detections

        boxes = getattr(results[0], "boxes", None)
        if boxes is None:
            return detections

        for class_id, confidence, xyxy in zip(
            boxes.cls, boxes.conf, boxes.xyxy
        ):
            name = str(self._names[int(class_id)]).strip().upper()
            detections.append(
                Detection(
                    type=PERSON_TYPE if name == PERSON_TYPE else name,
                    confidence=float(confidence),
                    bbox=[float(v) for v in xyxy],
                )
            )
        return detections

    def detect_hazard(self, frame: np.ndarray) -> List[Detection]:
        """COCO YOLO has no fire/smoke classes - hazard comes from RF-DETR."""
        return []