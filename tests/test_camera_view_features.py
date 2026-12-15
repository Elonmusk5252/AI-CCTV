import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QColor, QImage, QMouseEvent
    from PyQt6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

from app.config import AppConfig
from app.license import generate_key

try:
    from test_ui_smoke import sample_config
except ImportError:  # running as a package module
    from tests.test_ui_smoke import sample_config  # type: ignore


def _valid_config(tmp: str) -> AppConfig:
    config: AppConfig = sample_config()
    config.license_key_file = Path(tmp) / "license.json"
    config.license_key_file.write_text(
        json.dumps({"license_key": generate_key("Test", date.today() + timedelta(days=30), "test-secret")}),
        encoding="utf-8",
    )
    return config


def _frame(w: int = 320, h: int = 240) -> QImage:
    image = QImage(w, h, QImage.Format.Format_RGB888)
    image.fill(QColor("#336699").rgb())
    return image


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class CameraViewFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = _valid_config(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_snapshot_saves_png_file(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        view.set_frame(_frame())
        try:
            path = view.snapshot(self._tmp.name)
            self.assertIsNotNone(path)
            target = Path(path)
            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes()[:4], b"\x89PNG")
        finally:
            view.close()

    def test_snapshot_returns_none_without_frame(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        try:
            self.assertIsNone(view.snapshot(self._tmp.name))
        finally:
            view.close()

    def test_paint_with_status_elide_and_timestamp_does_not_crash(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        view.resize(400, 300)
        view.set_status("a deliberately long status message that must be elided", QColor("#22C55E").name())
        view.set_frame(_frame())
        try:
            pixmap = view.grab()
            self.assertFalse(pixmap.isNull())
        finally:
            view.close()

    def test_double_click_emits_fullscreen_requested(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        view.resize(400, 300)
        received = []
        view.fullscreen_requested.connect(received.append)
        try:
            event = QMouseEvent(
                QEvent.Type.MouseButtonDblClick,
                QPointF(200, 150),
                QPointF(200, 150),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            view.mouseDoubleClickEvent(event)
            self.assertEqual(received, [0])
        finally:
            view.close()

    def test_threat_badge_and_counters_paint_do_not_crash(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        view.resize(400, 300)
        view.set_frame(_frame())
        view.set_active_threat("FIRE")
        view.set_counters(3, 1)
        try:
            pixmap = view.grab()
            self.assertFalse(pixmap.isNull())
        finally:
            view.close()

    def test_detection_colors_map_by_type(self) -> None:
        from app.ui.camera_view import _DETECTION_COLORS
        from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE

        self.assertEqual(_DETECTION_COLORS[PERSON_TYPE], "#22C55E")
        self.assertEqual(_DETECTION_COLORS[WEAPON_TYPE], "#EF4444")
        self.assertEqual(_DETECTION_COLORS[FIRE_TYPE], "#F59E0B")
        self.assertEqual(_DETECTION_COLORS[SMOKE_TYPE], "#94A3B8")

    def test_display_fps_counts_frames(self) -> None:
        from app.ui.camera_view import CameraView

        view = CameraView(0, "Front Door")
        try:
            view.set_frame(_frame())
            view.set_frame(_frame())
            view.set_frame(_frame())
            self.assertEqual(view._frames_since_tick, 3)
            view._on_clock_tick()
            self.assertEqual(view._display_fps, 3)
            self.assertEqual(view._frames_since_tick, 0)
        finally:
            view.close()

    def test_paint_with_all_detection_types_does_not_crash(self) -> None:
        from app.ui.camera_view import CameraView
        from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE, Detection

        view = CameraView(0, "Front Door")
        view.resize(400, 300)
        view.set_frame(_frame())
        view.set_detections(
            [
                Detection(PERSON_TYPE, 0.9, [10, 10, 60, 120]),
                Detection(WEAPON_TYPE, 0.8, [30, 40, 50, 60]),
                Detection(FIRE_TYPE, 0.7, [100, 100, 140, 140]),
                Detection(SMOKE_TYPE, 0.6, [200, 150, 260, 220]),
            ]
        )
        try:
            pixmap = view.grab()
            self.assertFalse(pixmap.isNull())
        finally:
            view.close()


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class ModelCardAndThreatUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = _valid_config(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_model_card_built_with_threat_controls(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            self.assertTrue(hasattr(window, "fire_smoke_check"))
            self.assertTrue(hasattr(window, "fire_smoke_interval_spin"))
            self.assertTrue(hasattr(window, "weapon_refine_check"))
            self.assertTrue(hasattr(window, "refine_confidence_spin"))
            self.assertTrue(hasattr(window, "loiter_spin"))
            self.assertTrue(hasattr(window, "verify_button"))
        finally:
            window.close()

    def test_read_settings_updates_threat_config(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window.fire_smoke_check.setChecked(False)
            window.fire_smoke_interval_spin.setValue(6.0)
            window.weapon_refine_check.setChecked(False)
            window.refine_confidence_spin.setValue(0.75)
            window.max_refine_spin.setValue(4)
            window.fire_required_spin.setValue(1.5)
            window.fire_cooldown_spin.setValue(120)
            window.loiter_spin.setValue(45)
            window.loiter_cooldown_spin.setValue(180)
            ok = window._read_settings()
            self.assertTrue(ok)
            self.assertFalse(window.config.fire_smoke_enabled)
            self.assertEqual(window.config.fire_smoke_interval_sec, 6.0)
            self.assertFalse(window.config.weapon_refine_enabled)
            self.assertEqual(window.config.refine_confidence_threshold, 0.75)
            self.assertEqual(window.config.max_refine_boxes, 4)
            self.assertEqual(window.config.fire_smoke_required_seconds, 1.5)
            self.assertEqual(window.config.fire_smoke_cooldown_seconds, 120)
            self.assertEqual(window.config.loiter_seconds, 45)
            self.assertEqual(window.config.loiter_cooldown_seconds, 180)
        finally:
            window.close()

    def test_events_set_threat_badge(self) -> None:
        from app.events.event import SecurityEvent
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window._on_events(0, [SecurityEvent("FIRE", "cam", 0.0)])
            self.assertEqual(window._grid_views[0]._active_threat, "FIRE")
            window._on_events(0, [])
            self.assertEqual(window._grid_views[0]._active_threat, "")
        finally:
            window.close()

    def test_crossing_sets_counters(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window._on_crossing(0, 4, 2)
            view = window._grid_views[0]
            self.assertEqual(view._entered, 4)
            self.assertEqual(view._exited, 2)
        finally:
            window.close()


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class FullscreenAndSnapshotUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._config = _valid_config(self._tmp.name)
        self._config.snapshots_directory = Path(self._tmp.name) / "snapshots"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fullscreen_opens_receives_frames_and_closes(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window._on_fullscreen(0)
            self.assertIsNotNone(window._fullscreen_view)
            window._on_frame(0, _frame())
            self._app.processEvents()
            self.assertIsNotNone(window._fullscreen_view._frame)
            window._fullscreen_dialog.reject()
            self._app.processEvents()
            self.assertIsNone(window._fullscreen_view)
        finally:
            window.close()

    def test_snapshot_button_saves_selected_camera(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window._grid_views[0].set_frame(_frame())
            window._on_snapshot()
            self._app.processEvents()
            snaps = list(window.config.snapshots_directory.glob("*.png"))
            self.assertEqual(len(snaps), 1)
            self.assertEqual(snaps[0].read_bytes()[:4], b"\x89PNG")
        finally:
            window.close()

    def test_snapshot_without_frame_reports_message(self) -> None:
        from app.ui.main_window import MainWindow

        window = MainWindow(self._config)
        window.show()
        try:
            window._grid_views[0].clear_frame()
            window._on_snapshot()
            self.assertIn("No picture", window.status_label.text())
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
