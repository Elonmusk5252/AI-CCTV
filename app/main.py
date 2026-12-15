import argparse
import logging
import os
from pathlib import Path
from typing import Optional

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from app.config import load_config
from app.events.event import SecurityEvent
from app.pipeline import Pipeline
from app.vision.factory import build_detector

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NightWatch headless engine")
    parser.add_argument("--source", type=str, default=None, help="Video source (overrides config)")
    parser.add_argument("--config", type=str, default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--detector", type=str, default=None, choices=["rfdetr", "yolo"], help="Detector to use (overrides config)")
    return parser.parse_args()


def run_pipeline(source: Optional[str], config_path: str, detector_name: Optional[str]) -> None:
    """Runs the shared Pipeline (read -> detect -> rule -> event -> alert + store).

    Uses the same engine as the desktop UI, so the CLI gets snapshots, the
    local event store, cloud heartbeats and alert delivery for free.
    """
    config = load_config(Path(config_path))
    if source is not None:
        config.source = source
    if detector_name is not None:
        config.detector_name = detector_name

    detector = build_detector(config)
    pipeline = Pipeline(config, detector, source=config.source, on_event=_log_event)

    frames_seen = 0
    analysis_count = 0

    pipeline.connect()
    try:
        while not pipeline.stopped:
            result = pipeline.next_frame()
            if result is None:
                logger.info("End of stream; pipeline stopping.")
                break
            frames_seen += 1
            if result.analyzed:
                analysis_count += 1
    except KeyboardInterrupt:
        logger.info("User interrupted the pipeline.")
    except Exception:
        logger.exception("Pipeline crashed.")
    finally:
        pipeline.stop()
        logger.info(
            "Pipeline finished. Frames seen: %d, analyses run: %d",
            frames_seen,
            analysis_count,
        )


def _log_event(event: SecurityEvent) -> None:
    logger.info("ALERT %s: %s", event.severity, event.message)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    args = parse_args()

    config = load_config(Path(args.config))
    logging.getLogger().setLevel(config.log_level)

    run_pipeline(source=args.source, config_path=args.config, detector_name=args.detector)


if __name__ == "__main__":
    main()
