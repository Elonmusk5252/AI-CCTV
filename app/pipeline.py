import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import cv2
import numpy as np

from app.alerts.sender import AlertSender, build_sender
from app.camera.video_reader import VideoReader
from app.cloud import build_cloud_reporter
from app.config import AppConfig
from app.events.event import SecurityEvent
from app.events.store import EventStore
from app.rules.crossing_counter import CrossingCounter
from app.rules.fire_smoke_rule import FireSmokeRule
from app.rules.intrusion_rule import IntrusionRule
from app.rules.loitering_rule import LoiteringRule
from app.vision.detector import Detector, Detection

logger = logging.getLogger(__name__)


@dataclass
class FrameResult:
    frame: np.ndarray
    analyzed: bool = False
    detections: List[Detection] = field(default_factory=list)
    event: Optional[SecurityEvent] = None
    events: List[SecurityEvent] = field(default_factory=list)
    entered: int = 0
    exited: int = 0


class Pipeline:
    """Runs the NightWatch engine one frame at a time.

    Shared by the CLI (app/main.py) and the PyQt6 UI worker (app/ui/worker.py).
    """

    def __init__(
        self,
        config: AppConfig,
        detector: Detector,
        source: Optional[str] = None,
        on_event: Optional[Callable[[SecurityEvent], None]] = None,
        territory_mode: Optional[str] = None,
        territory_points: Optional[List[Tuple[float, float]]] = None,
        territory_line: Optional[List[Tuple[float, float]]] = None,
        camera_id: Optional[str] = None,
    ) -> None:
        self.config = config
        self.source = source or config.source
        self.on_event = on_event
        self.camera_id = camera_id or "camera-0"

        self.reader = VideoReader(
            source=self.source,
            width=config.width,
            height=config.height,
            read_timeout_sec=config.read_timeout_sec,
            reconnect_attempts=config.reconnect_attempts,
            reconnect_delay_sec=config.reconnect_delay_sec,
        )
        self.detector = detector
        self.rule = IntrusionRule(
            geofence_points=territory_points if territory_points is not None else config.geofence_points,
            mode=territory_mode if territory_mode is not None else config.geofence_mode,
            line_points=territory_line if territory_line is not None else config.geofence_line,
            detect_classes=config.detect_classes,
            night_window_enabled=config.night_window_enabled,
            night_start=config.night_start,
            night_end=config.night_end,
            required_seconds=config.debounce_required_seconds,
            cooldown_seconds=config.debounce_cooldown_seconds,
            camera_id=self.camera_id,
        )
        self.fire_smoke_rule = FireSmokeRule(
            required_seconds=config.fire_smoke_required_seconds,
            cooldown_seconds=config.fire_smoke_cooldown_seconds,
            camera_id=self.camera_id,
            class_confidences=config.class_confidences,
        )
        self.loitering_rule = LoiteringRule(
            territory_points=territory_points if territory_points is not None else config.geofence_points,
            territory_mode=territory_mode if territory_mode is not None else config.geofence_mode,
            loiter_seconds=config.loiter_seconds,
            cooldown_seconds=config.loiter_cooldown_seconds,
            camera_id=self.camera_id,
        )
        self.crossing_counter = CrossingCounter(
            line_points=territory_line if territory_line is not None else config.geofence_line,
            camera_id=self.camera_id,
        )
        self.sender: AlertSender = build_sender(
            config.alert_channel,
            config.whatsapp_number,
            wait_time=config.whatsapp_wait_time,
            close_time=config.whatsapp_close_time,
            phone_number_id=config.whatsapp_cloud_phone_id,
            access_token=config.whatsapp_cloud_token,
            template_name=config.whatsapp_cloud_template,
            template_language=config.whatsapp_cloud_language,
        )
        self.store = EventStore(config.store_database)
        self.reporter = build_cloud_reporter(config)

        self._frame_interval = 1.0 / max(config.analyze_fps, 0.1)
        self._last_analysis: Optional[float] = None
        self._last_hazard: Optional[float] = None
        self._hazard_interval = max(config.fire_smoke_interval_sec, 0.1)
        self._last_heartbeat: Optional[float] = None
        self._heartbeat_interval = max(config.cloud_heartbeat_interval_sec, 0)
        self._stopped = False

        # Watchdog: inference must never stall the live view (it runs on a
        # separate thread), but a model pass far slower than the budget is a
        # sign of a bad checkpoint/hardware mismatch and degrades the scan rate.
        self._inference_timeout = max(config.ai_inference_timeout_sec, 0.1)
        self._slow_passes_before_degrade = max(int(config.ai_slow_passes_before_degrade), 1)
        self._degraded_hazard_interval = max(config.fire_smoke_degraded_interval_sec, 1.0)
        self._consecutive_slow = 0
        self._degraded = False

    def connect(self) -> None:
        self.reader.connect()
        logger.info("Pipeline connected to %s", self.source)

    def stop(self) -> None:
        self._stopped = True
        self.reader.release()
        logger.info("Pipeline stopped")

    @property
    def stopped(self) -> bool:
        return self._stopped

    @property
    def degraded(self) -> bool:
        """True when inference has been repeatedly slower than the timeout.

        The live view is never blocked (inference runs on its own thread), but
        when the model is this slow the pipeline widens the fire/smoke scan
        interval to protect the rest of the system.
        """
        return self._degraded

    def _note_inference(self, duration: float) -> None:
        """Feeds one inference duration into the watchdog.

        A pass at or under the timeout proves the model is healthy and resets
        the counter. A pass over the timeout counts as slow; once enough slow
        passes have stacked up consecutively the pipeline degrades.
        """
        if duration <= self._inference_timeout:
            self._consecutive_slow = 0
            self._set_degraded(False)
            return
        self._consecutive_slow += 1
        if self._consecutive_slow >= self._slow_passes_before_degrade:
            self._set_degraded(True)
        else:
            logger.warning(
                "Inference pass took %.2fs (timeout %.2fs); %d more consecutive "
                "slow pass(es) before degrading",
                duration,
                self._inference_timeout,
                self._slow_passes_before_degrade - self._consecutive_slow,
            )

    def _set_degraded(self, degraded: bool) -> None:
        if degraded == self._degraded:
            return
        self._degraded = degraded
        if degraded:
            logger.warning(
                "Pipeline degraded: %d consecutive inference passes exceeded "
                "%.2fs; fire/smoke scan interval widened to %.1fs",
                self._consecutive_slow,
                self._inference_timeout,
                self._degraded_hazard_interval,
            )
        else:
            logger.info(
                "Pipeline recovered: inference back under %.2fs",
                self._inference_timeout,
            )

    def _effective_hazard_interval(self) -> float:
        """Hazard cadence for the current watchdog state.

        Degraded mode widens the fire/smoke scan interval (never below the
        normal one) so the heavy hazard model stops competing with the rest of
        the system until the pipeline recovers.
        """
        if self._degraded:
            return max(self._degraded_hazard_interval, self._hazard_interval)
        return self._hazard_interval

    def next_frame(self) -> Optional[FrameResult]:
        """Reads and analyzes the next frame. Returns None at end-of-stream.

        Frames are returned for display every time; AI analysis runs at
        `analyze_fps` (default 1 FPS) to keep low-end CPUs happy.
        """
        if self._stopped:
            return None

        frame = self.read_frame()
        if frame is None:
            return None

        now = time.monotonic()
        if self._last_analysis is not None and now - self._last_analysis < self._frame_interval:
            return FrameResult(frame=frame, analyzed=False)

        self._last_analysis = now
        return self.analyze(frame)

    def read_frame(self) -> Optional[np.ndarray]:
        """Reads the next frame WITHOUT running AI analysis.

        Used by the UI worker's capture loop, where display must keep flowing
        at full frame rate while inference runs on a separate thread. Returns
        None at end-of-stream (or when the reader gives up reconnecting).
        """
        if self._stopped:
            return None
        self._maybe_heartbeat()
        success, frame = self.reader.read()
        if not success:
            return None
        return frame

    def analyze(self, frame: np.ndarray) -> FrameResult:
        """Runs detection + all rules + event handling on one frame.

        Runs on the analysis thread (never the capture/GUI thread) so the live
        view is never blocked by inference. The frame is an owned numpy array,
        safe to use here while the capture loop reads the next one.

        Person/weapon detection runs every tick. Fire/smoke (the hazard model)
        is expensive, so it runs on its own slower cadence
        (`fire_smoke_interval_sec`) and is only evaluated when enabled.
        """
        now = time.monotonic()
        inference_started = now
        detections = self.detector.detect(frame)

        events: List[SecurityEvent] = []

        intrusion_event = self.rule.evaluate(detections)
        if intrusion_event is not None:
            events.append(intrusion_event)

        self.crossing_counter.update(detections, now)

        loitering_event = self.loitering_rule.evaluate(detections, now)
        if loitering_event is not None:
            events.append(loitering_event)

        if self.config.fire_smoke_enabled and (
            self._last_hazard is None or now - self._last_hazard >= self._effective_hazard_interval()
        ):
            self._last_hazard = now
            hazard_detections = self.detector.detect_hazard(frame)
            if hazard_detections:
                detections = detections + hazard_detections
                fire_event = self.fire_smoke_rule.evaluate(hazard_detections, now)
                if fire_event is not None:
                    events.append(fire_event)

        self._note_inference(time.monotonic() - inference_started)

        for event in events:
            self._handle_event(event, frame)

        return FrameResult(
            frame=frame,
            analyzed=True,
            detections=detections,
            event=events[0] if events else None,
            events=events,
            entered=self.crossing_counter.entered,
            exited=self.crossing_counter.exited,
        )

    def _maybe_heartbeat(self) -> None:
        if self._heartbeat_interval <= 0:
            return
        now = time.monotonic()
        if self._last_heartbeat is None or now - self._last_heartbeat >= self._heartbeat_interval:
            self._last_heartbeat = now
            try:
                self.reporter.heartbeat()
            except Exception:
                logger.exception("Cloud heartbeat failed")

    def _handle_event(self, event: SecurityEvent, frame: np.ndarray) -> None:
        try:
            snapshot_path = self._save_snapshot(event, frame)
            event.evidence_path = str(snapshot_path)
        except Exception:
            logger.exception("Failed to save snapshot for event %s", event.event_id)

        try:
            self.store.record(event)
        except Exception:
            logger.exception("Failed to store event %s in the local database", event.event_id)

        try:
            self.sender.send(event)
        except Exception:
            logger.exception("Alert delivery failed for event %s", event.event_id)

        try:
            self.reporter.report_event(event)
        except Exception:
            logger.exception("Cloud report failed for event %s", event.event_id)

        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:
                logger.exception("on_event callback failed")

    def _save_snapshot(self, event: SecurityEvent, frame: np.ndarray) -> Path:
        directory = Path(self.config.snapshots_directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(event.timestamp).strftime("%Y%m%d_%H%M%S")
        path = directory / f"{event.event_type.lower()}_{stamp}_{event.event_id[:8]}.jpg"
        cv2.imwrite(str(path), frame)
        logger.info("Snapshot saved: %s", path)
        return path
