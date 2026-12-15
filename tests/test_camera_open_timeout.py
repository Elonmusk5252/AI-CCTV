import unittest
from unittest import mock

from app.camera.video_reader import VideoReader


class RtspOpenTimeoutTests(unittest.TestCase):
    """A failing RTSP camera must fail fast, never block the capture thread."""

    def test_rtsp_never_uses_the_unbounded_default_open(self):
        reader = VideoReader(source="rtsp://cam/stream", read_timeout_sec=5.0)

        opened = []

        class FakeCapture:
            def set(self, *_args):
                return True

            def open(self, source, *_args):
                opened.append(source)
                return False

            def isOpened(self):  # noqa: N802 - OpenCV spelling
                return False

            def release(self):
                pass

        with mock.patch("cv2.VideoCapture", return_value=FakeCapture()):
            result = reader._open_capture()

        # Only the three timeout-bounded transports are tried. The old code
        # then called cv2.VideoCapture(source) with no timeout, which hangs
        # forever on a stalled camera and freezes the whole UI.
        self.assertEqual(opened, ["rtsp://cam/stream", "rtsp://cam/stream", "rtsp://cam/stream"])
        self.assertFalse(result.isOpened())


if __name__ == "__main__":
    unittest.main()