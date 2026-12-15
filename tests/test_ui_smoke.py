import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

from app.config import AppConfig
from app.license import generate_key


def sample_config() -> AppConfig:
    return AppConfig(
        source="footage.mp4",
        width=640,
        height=480,
        read_timeout_sec=3.0,
        reconnect_attempts=5,
        reconnect_delay_sec=5.0,
        analyze_fps=1.0,
        detector_name="yolo",
        detect_classes=["person"],
        confidence_threshold=0.5,
        rfdetr_model_size="nano",
        rfdetr_checkpoint=None,
        yolo_weights="yolov8n",
        geofence_points=[],
        geofence_mode="none",
        geofence_line=[],
        night_window_enabled=True,
        night_start="21:00",
        night_end="06:00",
        debounce_required_seconds=3.0,
        debounce_cooldown_seconds=60.0,
        alert_channel="log",
        whatsapp_number="",
        whatsapp_wait_time=20,
        whatsapp_close_time=10,
        whatsapp_cloud_phone_id="",
        whatsapp_cloud_token="",
        whatsapp_cloud_template="nightwatch_alert",
        whatsapp_cloud_language="en",
        license_grace_days=7,
        license_secret="test-secret",
        license_key_file=Path("data/license.json"),
        license_online_enabled=False,
        license_online_endpoint="https://nightwatch-api.example.com/api/v1/license/validate",
        license_online_timeout_sec=4,
        license_online_fallback_offline=True,
        cloud_enabled=False,
        cloud_endpoint="",
        cloud_heartbeat_interval_sec=300,
        store_database=Path("data/events.db"),
        snapshots_directory=Path("data/snapshots"),
        log_level="INFO",
    )


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class UISmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = sample_config()
        self._config.license_key_file = Path(self._tmp.name) / "license.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_license(self, key: str) -> None:
        self._config.license_key_file.write_text(json.dumps({"license_key": key}), encoding="utf-8")

    def test_valid_license_enables_start(self) -> None:
        from app.ui.main_window import MainWindow

        key = generate_key("Test", date.today() + timedelta(days=30), "test-secret")
        self._write_license(key)
        window = MainWindow(self._config)
        window.show()
        self._app.processEvents()
        try:
            self.assertTrue(window.start_button.isEnabled())
        finally:
            window.close()

    def test_invalid_license_disables_start(self) -> None:
        from app.ui.main_window import MainWindow

        self._write_license("not-a-valid-key")
        window = MainWindow(self._config)
        window.show()
        self._app.processEvents()
        try:
            self.assertFalse(window.start_button.isEnabled())
        finally:
            window.close()

    def test_territory_area_state_machine(self) -> None:
        from app.ui.main_window import MainWindow

        key = generate_key("Test", date.today() + timedelta(days=30), "test-secret")
        self._write_license(key)
        window = MainWindow(self._config)
        window.show()
        try:
            window.territory_combo.setCurrentIndex(1)  # Area
            window._on_toggle_territory()
            window._on_point_clicked(10.0, 10.0)
            window._on_point_clicked(100.0, 10.0)
            window._on_point_clicked(100.0, 100.0)
            window._on_toggle_territory()  # Finish
            self.assertEqual(len(window._geofence_points), 3)
            self.assertEqual(window._territory_mode, "area")
            self.assertFalse(window._geofence_drawing)
        finally:
            window.close()

    def test_territory_line_mode(self) -> None:
        from app.ui.main_window import MainWindow

        key = generate_key("Test", date.today() + timedelta(days=30), "test-secret")
        self._write_license(key)
        window = MainWindow(self._config)
        window.show()
        try:
            window.territory_combo.setCurrentIndex(2)  # Line
            window._on_toggle_territory()
            window._on_point_clicked(10.0, 10.0)
            window._on_point_clicked(100.0, 10.0)
            self.assertEqual(len(window._line_points), 2)
            self.assertEqual(window._territory_mode, "line")
            self.assertFalse(window._geofence_drawing)
        finally:
            window.close()

    def test_ai_toggle_flips_spec_view_and_settings_checkbox(self) -> None:
        from app.ui.main_window import MainWindow

        key = generate_key("Test", date.today() + timedelta(days=30), "test-secret")
        self._write_license(key)
        window = MainWindow(self._config)
        window.show()
        try:
            self.assertTrue(window._cameras[0].ai_enabled)
            window._on_ai_toggled(0)
            self.assertFalse(window._cameras[0].ai_enabled)
            self.assertFalse(window._grid_views[0]._ai_enabled)
            self.assertFalse(window._camera_forms[0]["ai"].isChecked())
            window._on_ai_toggled(0)  # back on
            self.assertTrue(window._cameras[0].ai_enabled)
            self.assertTrue(window._grid_views[0]._ai_enabled)
        finally:
            window.close()

    def test_territory_combo_syncs_to_selected_camera(self) -> None:
        from app.config import CameraSpec
        from app.ui.main_window import MainWindow

        key = generate_key("Test", date.today() + timedelta(days=30), "test-secret")
        self._write_license(key)
        window = MainWindow(self._config)
        window.show()
        try:
            window._cameras.append(CameraSpec(name="Second", source="0", territory_mode="line"))
            window._rebuild_grid()
            window._on_camera_selected(1)
            self.assertEqual(window.territory_combo.currentIndex(), 2)  # Line
            window._on_camera_selected(0)
            self.assertEqual(window.territory_combo.currentIndex(), 0)  # None
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
