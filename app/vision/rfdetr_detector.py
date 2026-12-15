import logging
import sys
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np
import torch

from app.vision.detector import PERSON_TYPE, WEAPON_TYPE, Detection, Detector

logger = logging.getLogger(__name__)

# Class ids produced by the fine-tuned CCTV-Weapon model: 0 -> person, 1 -> weapon.
DEFAULT_CLASS_MAP: Dict[int, str] = {0: PERSON_TYPE, 1: WEAPON_TYPE}
# The pretrained COCO base only knows class 0 (person). COCO id 1 is "bicycle",
# so mapping it to WEAPON would raise false HIGH alerts.
PRETRAINED_CLASS_MAP: Dict[int, str] = {0: PERSON_TYPE}


def select_class_map(
    checkpoint: Optional[str], class_map: Optional[Dict[int, str]] = None
) -> Dict[int, str]:
    """Picks the class map based on the model source.

    An explicit `class_map` always wins. Otherwise the pretrained base maps
    only person; a fine-tuned checkpoint maps person + weapon.
    """
    if class_map is not None:
        return dict(class_map)
    if checkpoint is None:
        return dict(PRETRAINED_CLASS_MAP)
    return dict(DEFAULT_CLASS_MAP)


class RFDETRDetector(Detector):
    """RF-DETR weapon + person detection behind the Detector interface.

    Loads RF-DETR (https://github.com/roboflow/rf-detr). If `checkpoint` is
    None, the pretrained COCO base is downloaded on first run (person works
    out of the box). Provide a fine-tuned checkpoint (trained via
    training/cctv_weapon_rfdetr_colab.ipynb) to also detect weapons.
    """

    def __init__(
        self,
        model_size: str = "base",
        checkpoint: Optional[str] = None,
        confidence_threshold: float = 0.5,
        class_map: Optional[Dict[int, str]] = None,
    ) -> None:
        self.model_size = model_size
        self.checkpoint = checkpoint
        self.confidence_threshold = confidence_threshold
        self.class_map = select_class_map(checkpoint, class_map)
        self._model = self._load_model()

    def _load_model(self):
        try:
            from rfdetr import RFDETR, RFDETRBase, RFDETRNano, RFDETRSmall
        except ImportError as error:
            raise RuntimeError("rfdetr is not installed; run: pip install rfdetr") from error

        try:
            if self.checkpoint:
                resolved_checkpoint = self.checkpoint
                given_path = Path(self.checkpoint)
                if not given_path.exists() and getattr(sys, "frozen", False):
                    # Search under _MEIPASS or next to exe
                    meipass = getattr(sys, "_MEIPASS", None)
                    exe_dir = Path(sys.executable).resolve().parent
                    candidates = []
                    if meipass:
                        candidates.extend([
                            Path(meipass) / self.checkpoint,
                            Path(meipass) / "_internal" / self.checkpoint,
                        ])
                    candidates.extend([
                        exe_dir / self.checkpoint,
                        exe_dir / "_internal" / self.checkpoint,
                    ])
                    for cand in candidates:
                        if cand.exists():
                            resolved_checkpoint = str(cand.resolve())
                            break

                logger.info("Loading RF-DETR from checkpoint %s (resolved: %s)", self.checkpoint, resolved_checkpoint)
                # Checkpoints can be saved with device="cuda" baked in; override
                # with the machine's actual device so CPU-only boxes can load them.
                device = "cuda" if torch.cuda.is_available() else "cpu"
                return RFDETR.from_checkpoint(resolved_checkpoint, device=device)

            variants = {
                "nano": RFDETRNano,
                "small": RFDETRSmall,
                "base": RFDETRBase,
            }
            variant_class = variants.get(self.model_size.lower(), RFDETRBase)
            logger.info("Loading pretrained RF-DETR %s (first run downloads weights)", self.model_size)
            return variant_class()
        except Exception as error:
            logger.exception("Failed to load RF-DETR model")
            raise RuntimeError("RF-DETR model load failed") from error

    def detect(self, frame: np.ndarray) -> List[Detection]:
        if frame is None or frame.size == 0:
            raise ValueError("Frame is empty")

        try:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            predictions = self._model.predict(frame_rgb, threshold=self.confidence_threshold)
        except Exception as error:
            logger.exception("RF-DETR inference failed")
            raise RuntimeError("RF-DETR inference failed") from error

        detections: List[Detection] = []
        if predictions is None:
            return detections

        class_ids = getattr(predictions, "class_id", None)
        confidences = getattr(predictions, "confidence", None)
        boxes = getattr(predictions, "xyxy", None)
        if class_ids is None or confidences is None or boxes is None:
            logger.warning("Unexpected RF-DETR prediction format; skipping frame")
            return detections

        for xyxy, confidence, class_id in zip(boxes, confidences, class_ids):
            object_type = self.class_map.get(int(class_id))
            if object_type is None:
                continue
            x1, y1, x2, y2 = map(float, xyxy)
            detections.append(
                Detection(
                    type=object_type,
                    confidence=float(confidence),
                    bbox=[x1, y1, x2, y2],
                )
            )

        return detections

    def detect_hazard(self, frame: np.ndarray) -> List[Detection]:
        """Alias of `detect` so this detector can serve as the fire/smoke model.

        ThreatDetector drives its hazard model through this hook. When this
        detector is built with class_map={0: FIRE, 1: SMOKE}, detect() already
        returns the right types, so the hook just forwards the call.
        """
        return self.detect(frame)
