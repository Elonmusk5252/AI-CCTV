import logging
import os

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from app.config import AppConfig
from app.vision.detector import Detector
from app.vision.rfdetr_detector import RFDETRDetector
from app.vision.threat_detector import HAZARD_CLASS_MAP, ThreatDetector
from app.vision.yolo_detector import YOLODetector

logger = logging.getLogger(__name__)


def build_detector(config: AppConfig) -> Detector:
    """Builds the AI stack: a person/vehicle model plus a fire/smoke model.

    The person/vehicle model comes from `model.detector` (YOLO COCO or RF-DETR).
    The fire/smoke hazard model is always RF-DETR when a checkpoint is set -
    YOLO COCO has no fire/smoke classes.
    """
    if config.detector_name == "yolo":
        primary: Detector = YOLODetector(
            weights=config.yolo_weights,
            confidence_threshold=config.confidence_threshold,
            classes=config.detect_classes,
        )
    elif config.detector_name == "rfdetr":
        primary = RFDETRDetector(
            model_size=config.rfdetr_model_size,
            checkpoint=config.rfdetr_checkpoint,
            confidence_threshold=config.confidence_threshold,
        )
    else:
        raise ValueError(f"Unknown detector: {config.detector_name!r}.")

    hazard = None
    if config.fire_smoke_enabled and config.fire_smoke_checkpoint:
        hazard = RFDETRDetector(
            model_size=config.fire_smoke_model_size,
            checkpoint=config.fire_smoke_checkpoint,
            confidence_threshold=config.confidence_threshold,
            class_map=dict(HAZARD_CLASS_MAP),
        )

    return ThreatDetector(
        person_weapon=primary,
        hazard=hazard,
        # Weapon refine re-runs the person model on person crops, which only
        # helps a model that has a weapon class. YOLO COCO has none, so the
        # extra inference per person would be wasted work.
        weapon_refine_enabled=config.weapon_refine_enabled
        and config.detector_name == "rfdetr",
        refine_margin_scale=config.refine_margin_scale,
        refine_confidence_threshold=config.refine_confidence_threshold,
        max_refine_boxes=config.max_refine_boxes,
    )