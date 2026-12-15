"""Model verification: precision/recall per class against labelled samples.

NightWatch ships a small labelled sample set under `config.verification_dir`
with one folder per expected class (person/, weapon/, fire/, smoke/). Running
verification reports precision/recall per class and marks the build PASS/FAIL
against the release thresholds below, so a model swap or a broken checkpoint
can never ship silently.

Thresholds are recall-based: weapon >= 0.70, fire >= 0.80, smoke >= 0.70,
person >= 0.85. Recall is the number of labelled sample images that produced a
detection of the right class. Precision is the share of that class's detections
that landed on a sample actually labelled that class (false positives pull it
down). A missing sample directory fails the gate so a broken bundle is caught.
"""

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

import cv2

from app.config import AppConfig
from app.vision.detector import (
    FIRE_TYPE,
    PERSON_TYPE,
    SMOKE_TYPE,
    WEAPON_TYPE,
    Detection,
    Detector,
)
from app.vision.factory import build_detector

logger = logging.getLogger(__name__)

# Release gate: minimum recall per class. Lower marks the build FAIL.
MIN_RECALL: Dict[str, float] = {
    PERSON_TYPE: 0.85,
    WEAPON_TYPE: 0.70,
    FIRE_TYPE: 0.80,
    SMOKE_TYPE: 0.70,
}

# Folder name -> object type for the bundled sample set.
CLASS_FOLDERS: Dict[str, str] = {
    "person": PERSON_TYPE,
    "weapon": WEAPON_TYPE,
    "fire": FIRE_TYPE,
    "smoke": SMOKE_TYPE,
}

_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp")


@dataclass
class VerificationEntry:
    object_type: str
    samples: int
    detected: int
    precision: float
    recall: float
    min_recall: float
    passed: bool

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class VerificationSummary:
    passed: bool
    report_path: str
    per_class: List[VerificationEntry] = field(default_factory=list)


def _load_images(directory: Path) -> Dict[str, List[Path]]:
    """Maps object_type -> labelled sample image paths under `directory`."""
    result: Dict[str, List[Path]] = {}
    if not directory.is_dir():
        logger.warning("Verification directory missing: %s", directory)
        return result
    for folder in sorted(directory.iterdir()):
        if not folder.is_dir():
            continue
        object_type = CLASS_FOLDERS.get(folder.name.lower())
        if object_type is None:
            continue
        images = sorted(
            path
            for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES
        )
        if images:
            result[object_type] = images
    return result


def _detect_all(detector: Detector, frame) -> List[Detection]:
    """Person/weapon plus fire/smoke detections for one verification frame."""
    detections: List[Detection] = []
    try:
        detections.extend(detector.detect(frame))
    except Exception as error:
        logger.warning("detect() failed on a verification image: %s", error)
    try:
        detections.extend(detector.detect_hazard(frame))
    except Exception as error:
        logger.warning("detect_hazard() failed on a verification image: %s", error)
    return detections


def _predictions_by_image(
    detector: Detector, images_by_class: Dict[str, List[Path]]
) -> Dict[Path, Set[str]]:
    predictions: Dict[Path, Set[str]] = {}
    for paths in images_by_class.values():
        for path in paths:
            frame = cv2.imread(str(path))
            if frame is None:
                logger.warning("Could not read verification image: %s", path)
                continue
            predictions[path] = {d.type for d in _detect_all(detector, frame)}
    return predictions


def _evaluate_class(
    object_type: str,
    paths: List[Path],
    predictions: Dict[Path, Set[str]],
) -> VerificationEntry:
    class_path_set = set(paths)
    true_positive = 0
    false_positive = 0
    for path, preds in predictions.items():
        if object_type not in preds:
            continue
        if path in class_path_set:
            true_positive += 1
        else:
            false_positive += 1

    detected = true_positive
    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
    recall = detected / len(paths) if paths else 0.0
    min_recall = MIN_RECALL.get(object_type, 0.7)
    return VerificationEntry(
        object_type=object_type,
        samples=len(paths),
        detected=detected,
        precision=precision,
        recall=recall,
        min_recall=min_recall,
        passed=recall >= min_recall,
    )


def run_verification(
    config: AppConfig, detector: Optional[Detector] = None
) -> VerificationSummary:
    """Runs the labelled-sample verification and returns the PASS/FAIL summary.

    A `detector` may be injected (tests use a fake). When None, the configured
    detector is built (this loads the real model, so it is slow and needs the
    model available).
    """
    if detector is None:
        detector = build_detector(config)

    directory = Path(config.verification_dir)
    images_by_class = _load_images(directory)
    predictions = _predictions_by_image(detector, images_by_class)

    entries = [
        _evaluate_class(object_type, paths, predictions)
        for object_type, paths in sorted(images_by_class.items())
    ]

    report_dir = directory
    try:
        report_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:  # pragma: no cover - defensive
        logger.warning("Could not create verification report dir: %s", error)

    report_path = report_dir / "report.json"
    report = {
        "passed": all(entry.passed for entry in entries) if entries else False,
        "per_class": [entry.to_dict() for entry in entries],
        "thresholds": dict(MIN_RECALL),
    }
    try:
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
        )
        logger.info("Verification report written to %s", report_path)
    except OSError as error:  # pragma: no cover - defensive
        logger.warning("Could not write verification report: %s", error)

    return VerificationSummary(
        passed=report["passed"],
        report_path=str(report_path),
        per_class=entries,
    )
