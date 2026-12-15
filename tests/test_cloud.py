import unittest
from types import SimpleNamespace

from app.cloud import NullCloudReporter, build_cloud_reporter


class CloudReporterTests(unittest.TestCase):
    def test_build_returns_null_reporter(self) -> None:
        config = SimpleNamespace(cloud_enabled=False)
        self.assertIsInstance(build_cloud_reporter(config), NullCloudReporter)

    def test_null_reporter_is_safe_noop(self) -> None:
        reporter = NullCloudReporter()
        reporter.heartbeat()
        reporter.report_event(object())
        self.assertIsNotNone(reporter)


if __name__ == "__main__":
    unittest.main()
