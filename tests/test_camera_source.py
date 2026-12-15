import unittest

from app.security import validate_camera_source


class CameraSourceValidationTests(unittest.TestCase):
    def test_accepts_allowed_schemes(self):
        self.assertEqual(validate_camera_source("rtsp://cam/stream"), "rtsp://cam/stream")
        self.assertEqual(validate_camera_source("http://cam/stream"), "http://cam/stream")

    def test_accepts_webcam_index(self):
        self.assertEqual(validate_camera_source("0"), "0")

    def test_accepts_relative_and_bare_names(self):
        self.assertEqual(validate_camera_source("demo/demo_fire.mp4"), "demo/demo_fire.mp4")
        self.assertEqual(validate_camera_source("cam-a"), "cam-a")

    def test_accepts_windows_absolute_path(self):
        # A drive letter parses as a one-letter scheme, which is not a real
        # scheme and must not be rejected.
        path = r"C:\Users\shop\clips\cam.mp4"
        self.assertEqual(validate_camera_source(path), path)
        self.assertEqual(validate_camera_source(r"D:/clips/cam.mp4"), r"D:/clips/cam.mp4")

    def test_rejects_unknown_scheme(self):
        with self.assertRaises(ValueError):
            validate_camera_source("ftp://cam/stream")

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            validate_camera_source("   ")


if __name__ == "__main__":
    unittest.main()