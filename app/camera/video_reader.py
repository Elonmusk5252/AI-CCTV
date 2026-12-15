import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple, Union

import cv2
import numpy as np

logger = logging.getLogger(__name__)

_EMPTY_FRAME = np.array([], dtype=np.uint8)

_AV = None  # lazy-imported PyAV (only needed for RTSP)


def _av_module():
    """Returns the `av` (PyAV) module, or None if it is not installed.

    PyAV is used for RTSP because OpenCV's FFmpeg backend can block forever
    inside `read()` (holding the GIL) when an RTSP stream stalls, which
    freezes the whole UI. PyAV lets us pass FFmpeg's `stimeout` socket
    timeout and releases the GIL during blocking IO, so a stalled camera
    times out and the app reconnects instead of hanging.
    """
    global _AV
    if _AV is None:
        try:
            import av  # noqa: PLC0415

            _AV = av
        except ImportError:
            _AV = False
    return _AV or None

# Serializes every cv2/FFmpeg call against the GUI's Qt allocations.
#
# NightWatch reads cameras in QThreads while the GUI thread paints frames.
# OpenCV's FFmpeg backend is not safe to run concurrently with Qt memory
# work: the FFmpeg decode/network activity in the worker thread corrupts the
# heap, and Qt later detects it (fast-fail 0xC0000409 in Qt6Core.dll's
# QtPrivate::sizedFree) during a paint. Reading with a single-threaded loop
# never crashes; running FFmpeg and Qt-paint at the same time does. So every
# cv2 call here takes CAPTURE_LOCK, and the GUI's frame painting takes the
# same lock - they can never overlap.
CAPTURE_LOCK = threading.Lock()


def _open_hint(source) -> str:
    """A short, friendly hint appended to open errors."""
    if isinstance(source, str) and source.lower().startswith("rtsp"):
        return (
            "  Check that the camera is reachable (IP/port), the username and "
            "password are correct, and that it supports RTSP. Common paths are "
            "/stream1, /h264 or /cam/realmonitor?channel=1&subtype=0."
        )
    return ""


@dataclass
class VideoReader:
    source: Union[str, int]
    width: Optional[int] = None
    height: Optional[int] = None
    read_timeout_sec: float = 3.0
    reconnect_attempts: int = 5
    reconnect_delay_sec: float = 5.0
    loop: bool = True
    capture: Optional[cv2.VideoCapture] = None
    av_container: Optional[object] = field(default=None, init=False, repr=False)
    av_stream: Optional[object] = field(default=None, init=False, repr=False)
    av_decode_iter: Optional[object] = field(default=None, init=False, repr=False)
    _last_read_time: float = field(default=0.0, init=False, repr=False)

    def is_file(self) -> bool:
        if isinstance(self.source, str):
            if "://" in self.source:
                return False
            try:
                return Path(self.source).exists()
            except Exception:
                return False
        return False

    def get_fps(self) -> float:
        if self.capture is not None:
            fps = self.capture.get(cv2.CAP_PROP_FPS)
            if fps > 0:
                return fps
        return 25.0

    def __post_init__(self) -> None:
        self.source = self._normalize_source(self.source)

    def _normalize_source(self, source: Union[str, int]) -> Union[str, int]:
        if isinstance(source, str) and source.isdigit():
            return int(source)
        return source

    def _is_rtsp(self) -> bool:
        return isinstance(self.source, str) and self.source.lower().startswith("rtsp")

    def _source_candidates(self) -> list:
        """Transport strategies to try for RTSP, most reliable first.

        FFmpeg's default RTSP transport is UDP, but many servers (e.g. Wowza)
        reject UDP outright with a 403 on SETUP and only serve TCP, so TCP is
        tried first, then the default, then explicit UDP. Each strategy is
        applied via OpenCV's OPENCV_FFMPEG_CAPTURE_OPTIONS (the ?tcp/?udp URL
        hack only works in a few players and corrupts the stream path).
        """
        if self._is_rtsp():
            return ["tcp", None, "udp"]
        return [None]

    @staticmethod
    def _timeout_ms(seconds: float, minimum: int, maximum: int) -> int:
        if not seconds or seconds <= 0:
            return minimum
        return max(minimum, min(int(seconds * 1000), maximum))

    def _is_connected(self) -> bool:
        if self.av_container is not None:
            return True
        return self.capture is not None and self.capture.isOpened()

    def connect(self) -> None:
        with CAPTURE_LOCK:
            self._connect_locked()

    def _connect_locked(self) -> None:
        if self._is_connected():
            logger.info("Already connected to source: %s", self.source)
            return

        last_error: Optional[str] = None
        if self._is_rtsp():
            av = _av_module()
            if av is not None:
                try:
                    container = self._av_open(av)
                except Exception as error:
                    # Keep the server's own words (e.g. "403 Forbidden") so the
                    # user is told WHY, not just told to check the basics.
                    last_error = str(error)
                    logger.warning(
                        "PyAV open failed for %s; falling back to OpenCV: %s",
                        self.source,
                        error,
                    )
                else:
                    self.av_container = container
                    self.av_stream = container.streams.video[0]
                    self.av_decode_iter = None
                    logger.info("Connected to RTSP source via PyAV: %s", self.source)
                    return

        capture = self._open_capture()
        if not capture.isOpened():
            message = f"Unable to open video source: {self.source}"
            if last_error:
                message += f" - server said: {last_error}"
            message += _open_hint(self.source)
            logger.error(message)
            raise RuntimeError(message)

        self.capture = capture
        logger.info("Connected to video source: %s", self.source)

    def _open_capture(self) -> cv2.VideoCapture:
        """Opens the source with the FFMPEG backend and hard timeouts.

        A plain `cv2.VideoCapture(url)` blocks forever on unreachable RTSP
        cameras and has no way to apply open/read timeouts afterwards, so we
        configure the capture *before* opening and try the TCP/UDP variants.
        """
        open_timeout = self._timeout_ms(self.read_timeout_sec, 5000, 15000)
        read_timeout = self._timeout_ms(self.read_timeout_sec, 3000, 10000)

        for transport in self._source_candidates():
            capture = cv2.VideoCapture()
            capture.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, open_timeout)
            capture.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, read_timeout)
            try:
                if transport is None:
                    os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
                else:
                    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
                        f"rtsp_transport;{transport}"
                    )
                if capture.open(self.source, cv2.CAP_FFMPEG):
                    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    if self.width is not None and self.height is not None and not self._is_rtsp():
                        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                    return capture
            except cv2.error:
                logger.warning(
                    "FFMPEG open failed for %s (transport=%s)",
                    self.source,
                    transport,
                    exc_info=True,
                )
            finally:
                os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
            capture.release()

        # Last resort: the default backend (works for webcams and many files).
        # RTSP is deliberately NOT retried here - every transport was already
        # tried above with timeouts applied, and an unbounded open on a stalled
        # camera hangs the capture thread (and so the whole UI) forever instead
        # of failing fast.
        if self._is_rtsp():
            return cv2.VideoCapture()

        capture = cv2.VideoCapture()
        capture.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, open_timeout)
        capture.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, read_timeout)
        if capture.open(self.source):
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return capture
        capture.release()
        return cv2.VideoCapture()

    def _av_open(self, av) -> object:
        """Opens an RTSP source with PyAV so FFmpeg's `stimeout` applies.

        OpenCV's FFmpeg backend can block forever inside `read()` (holding the
        GIL) when an RTSP stream stalls, which freezes the whole UI. PyAV
        passes FFmpeg's socket timeout through and releases the GIL during
        blocking IO, so a stalled camera times out after `read_timeout_sec`
        and the app reconnects instead of hanging.
        """
        stimeout_us = self._timeout_ms(self.read_timeout_sec, 3000, 10000) * 1000
        open_timeout = max(self.read_timeout_sec, 5.0)
        last_error: Optional[Exception] = None

        for transport in self._source_candidates():
            options = {
                "stimeout": str(stimeout_us),
                "fflags": "nobuffer",
            }
            if transport is not None:
                options["rtsp_transport"] = transport
                options["rtsp_flags"] = "prefer_tcp"
            try:
                container = av.open(self.source, options=options, timeout=open_timeout)
            except Exception as error:
                last_error = error
                logger.warning(
                    "PyAV open failed for %s (transport=%s): %s",
                    self.source,
                    transport,
                    error,
                )
                continue
            if not container.streams.video:
                container.close()
                last_error = RuntimeError(f"No video stream in {self.source}")
                continue
            return container

        if last_error is not None:
            raise last_error
        raise RuntimeError(f"Unable to open video source: {self.source}")

    def read(self) -> Tuple[bool, np.ndarray]:
        with CAPTURE_LOCK:
            success, frame = self._read_locked()
            if not success and self.loop and self.is_file():
                # A finite clip reaching its end is not a fault: restart it so
                # monitoring keeps running (demo clips, sample footage).
                # _release_locked, not release(): CAPTURE_LOCK is not reentrant.
                self._release_locked()
                self._connect_locked()
                success, frame = self._read_locked()

        # Throttling for local files (done outside CAPTURE_LOCK to avoid stalling other threads/GUI)
        if success and self.is_file():
            fps = self.get_fps()
            if fps > 0:
                interval = 1.0 / fps
                now = time.monotonic()
                if self._last_read_time == 0.0:
                    self._last_read_time = now
                elapsed = now - self._last_read_time
                if elapsed < interval:
                    # ponytail: sleep to match native FPS on local files, capping CPU/rendering usage
                    time.sleep(interval - elapsed)
                self._last_read_time = time.monotonic()

        return success, frame

    def _read_locked(self) -> Tuple[bool, np.ndarray]:
        if not self._is_connected():
            self._connect_locked()

        if not self._is_connected():
            message = "Video source is not connected"
            logger.error(message)
            raise RuntimeError(message)

        if self.av_container is not None:
            success, frame = self._av_read_locked()
            if not success and self._is_rtsp():
                return self._reconnect_and_read()
            return success, frame

        started = time.monotonic()
        success, frame = self.capture.read()

        if success:
            return True, frame

        elapsed = time.monotonic() - started
        logger.warning("Failed to read frame from %s (took %.2fs)", self.source, elapsed)
        if self._is_rtsp():
            return self._reconnect_and_read()
        return False, _EMPTY_FRAME

    def _av_read_locked(self) -> Tuple[bool, np.ndarray]:
        if self.av_container is None or self.av_stream is None:
            return False, _EMPTY_FRAME

        if self.av_decode_iter is None:
            self.av_decode_iter = iter(self.av_container.decode(self.av_stream))
        try:
            frame = next(self.av_decode_iter)
        except StopIteration:
            self.av_decode_iter = None
            return False, _EMPTY_FRAME
        except Exception as error:
            self.av_decode_iter = None
            logger.warning("PyAV decode failed for %s: %s", self.source, error)
            return False, _EMPTY_FRAME

        img = np.ascontiguousarray(frame.to_ndarray(format="bgr24"))
        return True, img

    def _reconnect_and_read(self) -> Tuple[bool, np.ndarray]:
        for attempt in range(1, self.reconnect_attempts + 1):
            logger.warning(
                "RTSP source %s dropped; reconnecting (attempt %d/%d)",
                self.source,
                attempt,
                self.reconnect_attempts,
            )
            try:
                self._release_locked()
            except Exception:
                logger.exception("Release during RTSP reconnect failed")
            time.sleep(self.reconnect_delay_sec)
            try:
                self._connect_locked()
            except RuntimeError as error:
                logger.warning("RTSP reconnect attempt %d failed: %s", attempt, error)
                continue
            if self.av_container is not None:
                success, frame = self._av_read_locked()
            else:
                success, frame = self.capture.read()
            if success:
                logger.info("Reconnected to RTSP source %s", self.source)
                return True, frame
        logger.error("Gave up reconnecting to RTSP source %s", self.source)
        return False, _EMPTY_FRAME

    def release(self) -> None:
        with CAPTURE_LOCK:
            self._release_locked()

    def _release_locked(self) -> None:
        if self.av_container is not None:
            try:
                self.av_container.close()
            except Exception:
                logger.exception("PyAV close failed for %s", self.source)
            self.av_container = None
            self.av_stream = None
            self.av_decode_iter = None
            logger.info("Released RTSP source: %s", self.source)
            return
        if self.capture is not None:
            self.capture.release()
            logger.info("Released video source: %s", self.source)
            self.capture = None
