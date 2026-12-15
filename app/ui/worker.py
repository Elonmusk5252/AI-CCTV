import logging
import queue
import threading
import time
from typing import Optional

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

from app.camera.scanner import scan_network
from app.camera.video_reader import VideoReader
from app.config import AppConfig, CameraSpec
from app.events.event import SecurityEvent
from app.pipeline import Pipeline
from app.vision.detector import Detection, Detector
from app.vision.factory import build_detector

logger = logging.getLogger(__name__)


def _to_qimage(frame: np.ndarray) -> QImage:
    """Converts a BGR frame to an owned RGB QImage using pure numpy.

    This runs inside the worker thread (the only thread that touches cv2).
    The QImage is an independent copy, so the GUI thread can paint it freely
    while the worker keeps reading. The GUI thread must never call into cv2 or
    convert numpy frames itself while a VideoCapture is streaming in another
    thread - concurrent cv2/memory work on the FFMPEG backend corrupts memory
    and crashes Qt during the paint (verified 0xC0000409 in Qt6Core.dll).
    """
    rgb = np.ascontiguousarray(frame[:, :, ::-1])
    height, width, channels = rgb.shape
    return QImage(rgb.data, width, height, channels * width, QImage.Format.Format_RGB888).copy()


class PipelineWorker(QThread):
    """Runs the monitoring Pipeline in a background thread.

    Frames are emitted as owned QImages (converted in this worker thread);
    detections are emitted as plain objects. The main thread only paints the
    QImage and never touches cv2.
    """

    frame_changed = pyqtSignal(object)      # QImage (owned RGB copy) for display
    detections_changed = pyqtSignal(object)  # list[Detection] from last analysis
    events_changed = pyqtSignal(object)      # list[SecurityEvent] from last analysis
    crossing_changed = pyqtSignal(int, int)  # (entered, exited)
    event_created = pyqtSignal(object)       # SecurityEvent
    status_changed = pyqtSignal(str)
    error_raised = pyqtSignal(str)
    stream_finished = pyqtSignal()

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._pipeline: Optional[Pipeline] = None

    def run(self) -> None:
        try:
            self._pipeline = Pipeline(
                config=self._config,
                detector=build_detector(self._config),
                source=self._config.source,
                on_event=self._emit_event,
            )
            self._pipeline.connect()
        except Exception as error:
            logger.exception("Failed to start the monitoring pipeline")
            self.error_raised.emit(f"Could not start: {error}")
            return

        self.status_changed.emit("Monitoring started")
        try:
            while not self.isInterruptionRequested():
                result = self._pipeline.next_frame()
                if result is None:
                    break
                image = _to_qimage(result.frame)
                self.frame_changed.emit(image)
                if result.analyzed:
                    self.detections_changed.emit(result.detections)
                    self.events_changed.emit(result.events)
                    self.crossing_changed.emit(result.entered, result.exited)
        except Exception as error:
            logger.exception("Monitoring pipeline crashed")
            self.error_raised.emit(f"Pipeline crashed: {error}")
        finally:
            if self._pipeline is not None:
                self._pipeline.stop()

        self.stream_finished.emit()

    def _emit_event(self, event: SecurityEvent) -> None:
        self.event_created.emit(event)

    def stop(self) -> None:
        """Requests a clean stop. May wait for the current read to return."""
        self.requestInterruption()


class CameraWorker(QThread):
    """Runs one camera feed in a background thread.

    Used for the multi-camera grid. Every signal carries the camera index so
    the main window can route frames/events to the right `CameraView`.

    - AI cameras run the full Pipeline (detect -> territory rule -> event).
    - Display-only cameras (ai_enabled=False) just read frames for the grid.

    Frames are emitted as owned QImages (converted in this worker thread);
    the main thread only paints the QImage and never touches cv2.
    """

    frame_changed = pyqtSignal(int, object)       # (camera_index, QImage)
    detections_changed = pyqtSignal(int, object)  # (camera_index, list[Detection])
    events_changed = pyqtSignal(int, object)      # (camera_index, list[SecurityEvent])
    crossing_changed = pyqtSignal(int, int, int)  # (camera_index, entered, exited)
    event_created = pyqtSignal(int, object)       # (camera_index, SecurityEvent)
    status_changed = pyqtSignal(int, str)
    error_raised = pyqtSignal(int, str)
    stream_finished = pyqtSignal(int)

    def __init__(self, camera_index: int, camera: CameraSpec, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._index = camera_index
        self._camera = camera
        self._config = config
        self._pipeline: Optional[Pipeline] = None
        self._reader: Optional[VideoReader] = None
        self._analyze_queue: Optional[queue.Queue] = None
        self._stop_analysis = threading.Event()

    def run(self) -> None:
        if self._camera.ai_enabled:
            self._run_ai()
        else:
            self._run_display_only()

    def _run_ai(self) -> None:
        try:
            self._pipeline = Pipeline(
                config=self._config,
                detector=build_detector(self._config),
                source=self._camera.source,
                on_event=self._emit_event,
                territory_mode=self._camera.territory_mode,
                territory_points=self._camera.territory_points,
                territory_line=self._camera.territory_line,
                camera_id=self._camera.name,
            )
            self._pipeline.connect()
        except Exception as error:
            logger.exception("Failed to start AI pipeline for camera %s", self._camera.name)
            self.error_raised.emit(self._index, f"{self._camera.name}: could not start ({error})")
            return

        self.status_changed.emit(self._index, f"{self._camera.name}: AI monitoring active")

        # AI inference runs on its own thread at `analyze_fps` on the latest
        # frame; the capture loop below only reads and displays, so the live
        # view stays at the full camera frame rate while detection runs in the
        # background (previously inference ran inline and throttled the feed
        # to one frame every model pass, freezing the live view on low-end
        # PCs).
        self._analyze_queue = queue.Queue(maxsize=1)
        self._stop_analysis.clear()
        analysis_thread = threading.Thread(target=self._analyze_loop, daemon=True)
        analysis_thread.start()

        interval = 1.0 / max(self._config.analyze_fps, 0.1)
        last_analysis: Optional[float] = None

        try:
            while not self.isInterruptionRequested():
                frame = self._pipeline.read_frame()
                if frame is None:
                    break
                # read() holds CAPTURE_LOCK internally (FFmpeg); the QImage
                # conversion is plain Qt/numpy work and must not extend the lock.
                image = _to_qimage(frame)
                self.frame_changed.emit(self._index, image)

                now = time.monotonic()
                if last_analysis is None or now - last_analysis >= interval:
                    last_analysis = now
                    self._push_for_analysis(frame)
        except Exception as error:
            logger.exception("AI camera %s crashed", self._camera.name)
            self.error_raised.emit(self._index, f"{self._camera.name}: read failed ({error})")
        finally:
            self._stop_analysis.set()
            analysis_thread.join(timeout=5.0)
            if self._pipeline is not None:
                self._pipeline.stop()
                self._pipeline = None

        self.stream_finished.emit(self._index)

    def _push_for_analysis(self, frame: np.ndarray) -> None:
        """Hands the newest frame to the analysis thread, dropping stale ones.

        maxsize=1 + latest-wins means inference always works on the freshest
        frame and never queues up behind the display rate.
        """
        analysis_queue = self._analyze_queue
        if analysis_queue is None:
            return
        try:
            analysis_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            analysis_queue.put_nowait(frame)
        except queue.Full:  # pragma: no cover - defensive
            pass

    def _analyze_loop(self) -> None:
        reported_error = False
        while not self._stop_analysis.is_set():
            analysis_queue = self._analyze_queue
            if analysis_queue is None:
                return
            try:
                frame = analysis_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                result = self._pipeline.analyze(frame)
            except Exception as error:
                logger.exception("AI inference failed for camera %s", self._camera.name)
                if not reported_error:
                    reported_error = True
                    self.error_raised.emit(
                        self._index, f"{self._camera.name}: AI error ({error})"
                    )
                continue
            reported_error = False
            self.detections_changed.emit(self._index, result.detections)
            self.events_changed.emit(self._index, result.events)
            self.crossing_changed.emit(self._index, result.entered, result.exited)

    def _run_display_only(self) -> None:
        try:
            self._reader = VideoReader(
                source=self._camera.source,
                width=self._config.width,
                height=self._config.height,
                read_timeout_sec=self._config.read_timeout_sec,
                reconnect_attempts=self._config.reconnect_attempts,
                reconnect_delay_sec=self._config.reconnect_delay_sec,
            )
            self._reader.connect()
        except Exception as error:
            logger.exception("Failed to open display-only camera %s", self._camera.name)
            self.error_raised.emit(self._index, f"{self._camera.name}: could not open ({error})")
            return

        self.status_changed.emit(self._index, f"{self._camera.name}: live view")
        try:
            while not self.isInterruptionRequested():
                success, frame = self._reader.read()
                if not success:
                    break
                # read() holds CAPTURE_LOCK internally (FFmpeg); the QImage
                # conversion is plain Qt/numpy work and must not extend the lock.
                image = _to_qimage(frame)
                self.frame_changed.emit(self._index, image)
        except Exception as error:
            logger.exception("Display-only camera %s crashed", self._camera.name)
            self.error_raised.emit(self._index, f"{self._camera.name}: read failed ({error})")
        finally:
            if self._reader is not None:
                self._reader.release()
                self._reader = None

        self.stream_finished.emit(self._index)

    def _emit_event(self, event: SecurityEvent) -> None:
        self.event_created.emit(self._index, event)

    def stop(self) -> None:
        """Requests a clean stop. May wait for the current read to return."""
        self.requestInterruption()
        self._stop_analysis.set()


class NetworkScanWorker(QThread):
    """Scans the local network for CCTV cameras in a background thread.

    Emits `scan_progress` strings, then `scan_finished` with a
    list[DiscoveredCamera] (or `scan_failed` with the error).
    """

    scan_progress = pyqtSignal(str)
    scan_finished = pyqtSignal(object)  # list[DiscoveredCamera]
    scan_failed = pyqtSignal(str)

    def __init__(self, timeout: float = 0.3, parent=None) -> None:
        super().__init__(parent)
        self._timeout = timeout

    def run(self) -> None:
        try:
            self.scan_progress.emit("Discovering your network...")

            def _on_progress(done: int, total: int) -> None:
                self.scan_progress.emit(f"Scanned {done} of {total} addresses...")

            results = scan_network(timeout=self._timeout, progress_cb=_on_progress)
        except Exception as error:  # pragma: no cover - defensive
            logger.exception("Network scan failed")
            self.scan_failed.emit(f"Scan failed: {error}")
            return
        self.scan_progress.emit("Scan finished.")
        self.scan_finished.emit(results)


class VerificationWorker(QThread):
    """Runs model verification on the labelled sample set in a background thread.

    Verification loads the real detector and runs it over every sample image,
    so it is slow; it must never run on the GUI thread (the app's "no freeze"
    contract). Emits `verification_finished` with a `VerificationSummary`, or
    `verification_failed` with the message to show.
    """

    verification_finished = pyqtSignal(object)  # VerificationSummary
    verification_failed = pyqtSignal(str)

    def __init__(self, config: AppConfig, detector: Optional[Detector] = None, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._detector = detector

    def run(self) -> None:
        from app.vision.verify import run_verification

        try:
            summary = run_verification(self._config, self._detector)
        except Exception as error:  # pragma: no cover - defensive
            logger.exception("Model verification failed")
            self.verification_failed.emit(f"Verification failed: {error}")
            return
        self.verification_finished.emit(summary)
