"""NightWatch main window.

Professional multi-camera monitoring UI:
  - Header bar: brand, navigation (Monitor / Settings), license status, Start/Stop.
  - Monitor: grid of live camera tiles (one per configured camera) where each
    tile shows the feed, a per-camera AI chip, detection/territory overlays,
    and the event log. Territory is drawn per camera by clicking its feed.
  - Settings: a dedicated tab with every option grouped into cards (Cameras,
    Territory, Night Window, Alerts, License, Advanced).
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QTime, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig, CameraSpec, save_config
from app.events.event import SecurityEvent
from app.license import build_license_store, get_device_id
from app.ui import theme
from app.ui.camera_view import CameraView
from app.ui.scan_dialog import ScanDialog
from app.ui.worker import CameraWorker, VerificationWorker

logger = logging.getLogger(__name__)

MAX_AREA_POINTS = 10
GRID_COLUMNS = 2


def cameras_from_config(config: AppConfig) -> List[CameraSpec]:
    """The camera list, falling back to the legacy single source."""
    if config.sources:
        return list(config.sources)
    return [
        CameraSpec(
            name="Main Camera",
            source=config.source,
            territory_mode=config.geofence_mode,
            territory_points=list(config.geofence_points),
            territory_line=list(config.geofence_line),
        )
    ]


def _empty_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setWordWrap(True)
    return label


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig, autostart: bool = False, auto_monitor: bool = False) -> None:
        super().__init__()
        self.config = config
        self._autostart = autostart
        self._auto_monitor = auto_monitor
        self._tray = None

        self._cameras: List[CameraSpec] = cameras_from_config(config)
        self._workers: List[Optional[CameraWorker]] = []
        self._monitoring = False
        self._verify_worker: Optional[VerificationWorker] = None
        self._selected_camera = 0
        self._geofence_drawing = False
        self._pending_points: List[Tuple[float, float]] = []
        self._license = build_license_store(config).status()
        self._fullscreen_dialog: Optional[QDialog] = None
        self._fullscreen_view: Optional[CameraView] = None
        self._fullscreen_index = -1

        self.setWindowTitle("NightWatch — AI CCTV Monitor")
        self.resize(1320, 820)
        self.setMinimumSize(1024, 640)

        self._build_ui()
        self._apply_license_state()
        self._rebuild_grid()
        self.territory_combo.setCurrentIndex(self._territory_index())
        self._apply_territory_view()
        self._maybe_autostart_monitoring()

    # ------------------------------------------------------------------ UI ---
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_body(), stretch=1)
        self.setCentralWidget(central)

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("headerBar")
        header.setFixedHeight(64)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(10)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        title = QLabel("NightWatch")
        title.setObjectName("brandTitle")
        subtitle = QLabel("AI CCTV Monitor")
        subtitle.setObjectName("brandSubtitle")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        layout.addLayout(brand)

        layout.addSpacing(24)

        self.nav_monitor = QPushButton("Monitor")
        self.nav_monitor.setObjectName("navButton")
        self.nav_monitor.setCheckable(True)
        self.nav_monitor.setChecked(True)
        self.nav_monitor.clicked.connect(lambda: self._show_page(0))
        self.nav_settings = QPushButton("Settings")
        self.nav_settings.setObjectName("navButton")
        self.nav_settings.setCheckable(True)
        self.nav_settings.clicked.connect(lambda: self._show_page(1))
        layout.addWidget(self.nav_monitor)
        layout.addWidget(self.nav_settings)

        layout.addStretch(1)

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(False)
        self.status_label.setMaximumWidth(320)
        layout.addWidget(self.status_label)

        self.license_label = QLabel("")
        self.license_label.setWordWrap(True)
        self.license_label.setMaximumWidth(280)
        layout.addWidget(self.license_label, stretch=0)

        self.start_button = QPushButton("Start Monitoring")
        self.start_button.setObjectName("primaryButton")
        self.start_button.clicked.connect(self._on_start_stop)
        layout.addWidget(self.start_button)

        return header

    def _build_body(self) -> QWidget:
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_monitor_page())
        self.stack.addWidget(self._build_settings_page())
        return self.stack

    def _build_monitor_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(10)
        splitter.addWidget(self.grid_container)

        splitter.addWidget(self._build_event_panel())
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([960, 300])

        layout.addWidget(splitter, stretch=1)
        layout.addWidget(self._build_monitor_footer())
        return page

    def _build_event_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("eventPanel")
        panel.setMinimumWidth(260)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QLabel("Event Log")
        header.setObjectName("sectionTitle")
        layout.addWidget(header)

        self.event_log = QPlainTextEdit()
        self.event_log.setReadOnly(True)
        self.event_log.setMaximumBlockCount(500)
        layout.addWidget(self.event_log, stretch=1)

        legend = QLabel(
            "AI ON  = person detection + territory checks on this camera.\n"
            "AI OFF = live view only (no alerts from this camera)."
        )
        legend.setObjectName("faint")
        legend.setWordWrap(True)
        layout.addWidget(legend)
        return panel

    def _build_monitor_footer(self) -> QWidget:
        footer = QFrame()
        footer.setObjectName("eventPanel")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        self.territory_combo = QComboBox()
        self.territory_combo.addItems(
            ["None (alert anywhere)", "Area (mark territory)", "Line (mark crossing line)"]
        )
        self.territory_combo.currentIndexChanged.connect(self._on_territory_mode_changed)
        layout.addWidget(QLabel("Territory:"))
        layout.addWidget(self.territory_combo)

        self.draw_button = QPushButton("Mark Territory")
        self.draw_button.clicked.connect(self._on_toggle_territory)
        layout.addWidget(self.draw_button)

        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("ghostButton")
        self.clear_button.clicked.connect(self._on_clear_territory)
        layout.addWidget(self.clear_button)

        self.snapshot_button = QPushButton("Save Snapshot")
        self.snapshot_button.setObjectName("ghostButton")
        self.snapshot_button.setToolTip(
            "Save the selected camera's current frame as a PNG picture."
        )
        self.snapshot_button.clicked.connect(self._on_snapshot)
        layout.addWidget(self.snapshot_button)

        self.territory_hint = QLabel("")
        self.territory_hint.setObjectName("muted")
        layout.addWidget(self.territory_hint, stretch=1)
        hint = QLabel("Double-click a camera for fullscreen (Esc to close)")
        hint.setObjectName("faint")
        layout.addWidget(hint)
        return footer

    def _build_settings_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        outer = QVBoxLayout(content)
        outer.setContentsMargins(18, 16, 18, 24)
        outer.setSpacing(14)

        outer.addWidget(self._build_cameras_card())
        outer.addWidget(self._build_night_card())
        outer.addWidget(self._build_alerts_card())
        outer.addWidget(self._build_model_card())
        outer.addWidget(self._build_license_card())
        outer.addWidget(self._build_advanced_card())

        save_row = QHBoxLayout()
        self.save_button = QPushButton("Save Settings")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setFixedWidth(200)
        self.save_button.clicked.connect(self._on_save_settings)
        save_row.addWidget(self.save_button)
        save_row.addStretch(1)
        outer.addLayout(save_row)
        outer.addStretch(1)

        scroll.setWidget(content)
        return scroll

    def _card(self, title: str) -> Tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        return frame, layout

    # --- settings cards ------------------------------------------------------
    def _build_cameras_card(self) -> QWidget:
        frame, layout = self._card("Cameras")
        intro = QLabel(
            "Add every camera you want to watch. Tick AI to send its feed through "
            "detection and territory checks; untick it for live view only. "
            "Each camera keeps its own territory (drawn on its feed)."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self._camera_rows_container = QWidget()
        self._camera_rows_layout = QVBoxLayout(self._camera_rows_container)
        self._camera_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._camera_rows_layout.setSpacing(6)
        layout.addWidget(self._camera_rows_container)

        add_button = QPushButton("+ Add Camera")
        add_button.setObjectName("ghostButton")
        add_button.clicked.connect(self._on_add_camera)
        layout.addWidget(add_button)

        scan_button = QPushButton("Scan Network for Cameras...")
        scan_button.setObjectName("ghostButton")
        scan_button.setToolTip(
            "Automatically look for IP cameras / DVRs on your local network "
            "and add the ones you find."
        )
        scan_button.clicked.connect(self._on_scan_network)
        layout.addWidget(scan_button)

        self._rebuild_camera_rows()
        return frame

    def _build_night_card(self) -> QWidget:
        frame, layout = self._card("Night Window")
        self.night_enabled_check = QCheckBox("Only alert during the night window")
        self.night_enabled_check.setChecked(self.config.night_window_enabled)
        layout.addWidget(self.night_enabled_check)

        row = QHBoxLayout()
        self.night_start_edit = QTimeEdit()
        self.night_start_edit.setDisplayFormat("HH:mm")
        self.night_start_edit.setTime(QTime.fromString(self.config.night_start, "HH:mm"))
        self.night_end_edit = QTimeEdit()
        self.night_end_edit.setDisplayFormat("HH:mm")
        self.night_end_edit.setTime(QTime.fromString(self.config.night_end, "HH:mm"))
        row.addWidget(QLabel("Start:"))
        row.addWidget(self.night_start_edit)
        row.addSpacing(16)
        row.addWidget(QLabel("End:"))
        row.addWidget(self.night_end_edit)
        row.addStretch(1)
        layout.addLayout(row)
        return frame

    def _build_alerts_card(self) -> QWidget:
        frame, layout = self._card("Alerts")
        form = QFormLayout()
        form.setSpacing(10)

        self.channel_combo = QComboBox()
        self.channel_combo.addItems(["Log only", "WhatsApp (free)", "WhatsApp Cloud (paid)"])
        self.channel_combo.setCurrentIndex(
            {"log": 0, "whatsapp": 1, "whatsapp_cloud": 2}.get(self.config.alert_channel, 0)
        )
        form.addRow("Alert channel:", self.channel_combo)

        self.number_edit = QLineEdit(self.config.whatsapp_number)
        self.number_edit.setPlaceholderText("+9198xxxxxxxx")
        form.addRow("WhatsApp number:", self.number_edit)

        self.cloud_phone_id_edit = QLineEdit(self.config.whatsapp_cloud_phone_id)
        self.cloud_phone_id_edit.setPlaceholderText("e.g. 123456789012345")
        form.addRow("Cloud phone id:", self.cloud_phone_id_edit)

        self.cloud_token_edit = QLineEdit(self.config.whatsapp_cloud_token)
        self.cloud_token_edit.setPlaceholderText("Meta access token")
        self.cloud_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Cloud token:", self.cloud_token_edit)

        self.cloud_template_edit = QLineEdit(self.config.whatsapp_cloud_template)
        self.cloud_template_edit.setPlaceholderText("nightwatch_alert")
        form.addRow("Cloud template:", self.cloud_template_edit)

        layout.addLayout(form)
        return frame

    def _build_model_card(self) -> QWidget:
        frame, layout = self._card("AI Model & Threats")
        intro = QLabel(
            "Weapon/person detection runs every tick. Fire/smoke runs on its own "
            "slower cadence to save CPU. Loitering alerts when a person stays in "
            "the territory too long."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(10)

        self.fire_smoke_check = QCheckBox("Detect fire and smoke")
        self.fire_smoke_check.setChecked(self.config.fire_smoke_enabled)
        layout.addWidget(self.fire_smoke_check)

        self.fire_smoke_interval_spin = QDoubleSpinBox()
        self.fire_smoke_interval_spin.setRange(0.5, 30.0)
        self.fire_smoke_interval_spin.setSingleStep(0.5)
        self.fire_smoke_interval_spin.setValue(self.config.fire_smoke_interval_sec)
        form.addRow("Fire/smoke scan every (sec):", self.fire_smoke_interval_spin)

        self.weapon_refine_check = QCheckBox("Re-scan person crops for small weapons")
        self.weapon_refine_check.setChecked(self.config.weapon_refine_enabled)
        layout.addWidget(self.weapon_refine_check)

        self.refine_confidence_spin = QDoubleSpinBox()
        self.refine_confidence_spin.setRange(0.1, 0.95)
        self.refine_confidence_spin.setSingleStep(0.05)
        self.refine_confidence_spin.setDecimals(2)
        self.refine_confidence_spin.setValue(self.config.refine_confidence_threshold)
        form.addRow("Weapon refine confidence:", self.refine_confidence_spin)

        self.max_refine_spin = QSpinBox()
        self.max_refine_spin.setRange(1, 32)
        self.max_refine_spin.setValue(self.config.max_refine_boxes)
        form.addRow("Max refine boxes:", self.max_refine_spin)

        self.fire_required_spin = QDoubleSpinBox()
        self.fire_required_spin.setRange(0.0, 10.0)
        self.fire_required_spin.setSingleStep(0.5)
        self.fire_required_spin.setValue(self.config.fire_smoke_required_seconds)
        form.addRow("Fire/smoke hold (sec):", self.fire_required_spin)

        self.fire_cooldown_spin = QSpinBox()
        self.fire_cooldown_spin.setRange(10, 3600)
        self.fire_cooldown_spin.setValue(int(self.config.fire_smoke_cooldown_seconds))
        form.addRow("Fire/smoke cooldown (sec):", self.fire_cooldown_spin)

        self.loiter_spin = QSpinBox()
        self.loiter_spin.setRange(5, 600)
        self.loiter_spin.setValue(int(self.config.loiter_seconds))
        form.addRow("Loiter alert after (sec):", self.loiter_spin)

        self.loiter_cooldown_spin = QSpinBox()
        self.loiter_cooldown_spin.setRange(30, 3600)
        self.loiter_cooldown_spin.setValue(int(self.config.loiter_cooldown_seconds))
        form.addRow("Loiter cooldown (sec):", self.loiter_cooldown_spin)

        layout.addLayout(form)

        verify_row = QHBoxLayout()
        self.verify_button = QPushButton("Run Verification")
        self.verify_button.setObjectName("ghostButton")
        self.verify_button.setToolTip(
            "Test the installed models against the bundled sample images and "
            "report precision/recall per class."
        )
        self.verify_button.clicked.connect(self._on_run_verification)
        verify_row.addWidget(self.verify_button)
        verify_row.addStretch(1)
        layout.addLayout(verify_row)

        self.verify_result_label = QLabel("")
        self.verify_result_label.setObjectName("muted")
        self.verify_result_label.setWordWrap(True)
        layout.addWidget(self.verify_result_label)
        return frame

    def _build_license_card(self) -> QWidget:
        frame, layout = self._card("License")
        row = QHBoxLayout()
        device_button = QPushButton("Copy Device Code")
        device_button.clicked.connect(self._on_copy_device_code)
        key_button = QPushButton("Enter License Key")
        key_button.clicked.connect(self._on_enter_license)
        row.addWidget(device_button)
        row.addWidget(key_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.settings_license_label = QLabel("")
        self.settings_license_label.setWordWrap(True)
        layout.addWidget(self.settings_license_label)
        return frame

    def _build_advanced_card(self) -> QWidget:
        frame, layout = self._card("Advanced")
        form = QFormLayout()
        form.setSpacing(10)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 30)
        self.fps_spin.setValue(int(round(self.config.analyze_fps)))
        form.addRow("Analysis rate (frames/sec):", self.fps_spin)

        self.confidence_spin = QDoubleSpinBox()
        self.confidence_spin.setRange(0.1, 0.99)
        self.confidence_spin.setSingleStep(0.05)
        self.confidence_spin.setDecimals(2)
        self.confidence_spin.setValue(self.config.confidence_threshold)
        form.addRow("Detection confidence:", self.confidence_spin)

        self.required_spin = QDoubleSpinBox()
        self.required_spin.setRange(0.5, 30.0)
        self.required_spin.setSingleStep(0.5)
        self.required_spin.setValue(self.config.debounce_required_seconds)
        form.addRow("Hold time before alert (sec):", self.required_spin)

        self.cooldown_spin = QSpinBox()
        self.cooldown_spin.setRange(10, 3600)
        self.cooldown_spin.setValue(int(self.config.debounce_cooldown_seconds))
        form.addRow("Cooldown between alerts (sec):", self.cooldown_spin)

        layout.addLayout(form)
        return frame

    # --- camera rows ---------------------------------------------------------
    def _on_add_camera(self) -> None:
        self._cameras.append(CameraSpec(name=f"Camera {len(self._cameras) + 1}", source="0"))
        self._rebuild_camera_rows()

    def _on_scan_network(self) -> None:
        dialog = ScanDialog(self)
        dialog.cameras_selected.connect(self._on_discovered_cameras)
        dialog.exec()

    def _on_discovered_cameras(self, cameras) -> None:
        for entry in cameras:
            name = entry.get("name") or f"Camera {len(self._cameras) + 1}"
            source = (entry.get("source") or "").strip()
            if not source:
                continue
            self._cameras.append(CameraSpec(name=name, source=source, ai_enabled=True))
        self._rebuild_camera_rows()
        self._set_status(f"Added {len(cameras)} camera(s) from the scan.")

    def _on_remove_camera(self, index: int) -> None:
        if len(self._cameras) <= 1:
            QMessageBox.information(self, "Camera", "At least one camera must remain.")
            return
        self._cameras.pop(index)
        self._rebuild_camera_rows()
        self._selected_camera = min(self._selected_camera, len(self._cameras) - 1)

    def _rebuild_camera_rows(self) -> None:
        while self._camera_rows_layout.count():
            item = self._camera_rows_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        self._camera_forms: List[Dict] = []
        for index, camera in enumerate(self._cameras):
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)

            name_edit = QLineEdit(camera.name)
            name_edit.setPlaceholderText("Camera name")
            name_edit.setMaximumWidth(170)
            row_layout.addWidget(name_edit)

            source_edit = QLineEdit(camera.source)
            source_edit.setPlaceholderText("rtsp://... or video file")
            row_layout.addWidget(source_edit, stretch=1)

            browse = QPushButton("Browse...")
            browse.setObjectName("ghostButton")
            browse.clicked.connect(lambda _=False, idx=index: self._on_browse_camera_source(idx))
            row_layout.addWidget(browse)

            ai_check = QCheckBox("AI")
            ai_check.setChecked(camera.ai_enabled)
            ai_check.setToolTip("Send this camera through person detection + territory checks")
            row_layout.addWidget(ai_check)

            enabled_check = QCheckBox("Enabled")
            enabled_check.setChecked(camera.enabled)
            row_layout.addWidget(enabled_check)

            remove = QPushButton("Remove")
            remove.setObjectName("dangerButton")
            remove.clicked.connect(lambda _=False, idx=index: self._on_remove_camera(idx))
            row_layout.addWidget(remove)

            self._camera_rows_layout.addWidget(row)
            self._camera_forms.append(
                {
                    "widget": row,
                    "name": name_edit,
                    "source": source_edit,
                    "ai": ai_check,
                    "enabled": enabled_check,
                }
            )

    def _on_browse_camera_source(self, index: int) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select video file", "", "Video files (*.mp4 *.avi *.mkv *.mov);;All files (*)"
        )
        if path and index < len(self._camera_forms):
            self._camera_forms[index]["source"].setText(path)

    # --- navigation ----------------------------------------------------------
    def _show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav_monitor.setChecked(index == 0)
        self.nav_settings.setChecked(index == 1)
        if index == 1:
            self._sync_camera_forms_to_cameras()
            self._rebuild_camera_rows()

    def _sync_camera_forms_to_cameras(self) -> None:
        """Copies unsaved edits from the settings camera rows back into the
        in-memory specs so navigating away never loses them."""
        for index, form in enumerate(self._camera_forms):
            if index >= len(self._cameras):
                break
            camera = self._cameras[index]
            camera.name = form["name"].text().strip() or f"Camera {index + 1}"
            camera.source = form["source"].text().strip()
            camera.ai_enabled = form["ai"].isChecked()
            camera.enabled = form["enabled"].isChecked()

    # --- camera grid ---------------------------------------------------------
    def _rebuild_grid(self) -> None:
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        self._grid_views: List[CameraView] = []
        if not self._cameras:
            self.grid_layout.addWidget(_empty_label("No cameras configured. Open Settings and add one."), 0, 0)
            return

        self._selected_camera = min(self._selected_camera, len(self._cameras) - 1)
        single = len(self._cameras) == 1
        for index, camera in enumerate(self._cameras):
            view = CameraView(index, camera.name)
            view.camera_selected.connect(self._on_camera_selected)
            view.point_clicked.connect(self._on_camera_point_clicked)
            view.ai_toggled.connect(self._on_ai_toggled)
            view.fullscreen_requested.connect(self._on_fullscreen)
            view.set_ai_enabled(camera.ai_enabled)
            view.set_selected(index == self._selected_camera)
            view.set_territory(camera.territory_mode, camera.territory_points, camera.territory_line)
            row, col = divmod(index, GRID_COLUMNS)
            span = GRID_COLUMNS if single else 1
            self.grid_layout.addWidget(view, row, col, 1, span)
            self._grid_views.append(view)

    def _apply_territory_view(self) -> None:
        for index, view in enumerate(self._grid_views):
            camera = self._cameras[index]
            view.set_territory(camera.territory_mode, camera.territory_points, camera.territory_line)
            view.set_selected(index == self._selected_camera)
            if index == self._selected_camera:
                self._sync_territory_combo()
                self.territory_hint.setText(self._territory_hint_text())

    def _sync_territory_combo(self) -> None:
        """Points the territory dropdown at the *selected* camera's mode."""
        target = self._territory_index()
        if self.territory_combo.currentIndex() != target:
            self.territory_combo.blockSignals(True)
            self.territory_combo.setCurrentIndex(target)
            self.territory_combo.blockSignals(False)

    def _on_camera_selected(self, index: int) -> None:
        self._selected_camera = index
        self._apply_territory_view()

    def _on_camera_point_clicked(self, index: int, x: float, y: float) -> None:
        self._selected_camera = index
        self._apply_territory_view()
        self._on_point_clicked(x, y)

    # --- AI chip toggle ------------------------------------------------------
    def _on_ai_toggled(self, index: int) -> None:
        """The AI ON/OFF chip on a camera tile was clicked."""
        if index >= len(self._cameras):
            return
        camera = self._cameras[index]
        camera.ai_enabled = not camera.ai_enabled
        self._grid_views[index].set_ai_enabled(camera.ai_enabled)
        self._sync_camera_form_ai(index, camera.ai_enabled)
        if self._monitoring:
            self._restart_camera_worker(index)
        else:
            self._set_status(
                f"'{camera.name}' AI {'ON' if camera.ai_enabled else 'OFF'}"
                " — press Save Settings to keep"
            )

    def _sync_camera_form_ai(self, index: int, enabled: bool) -> None:
        if hasattr(self, "_camera_forms") and index < len(self._camera_forms):
            check = self._camera_forms[index]["ai"]
            check.blockSignals(True)
            check.setChecked(enabled)
            check.blockSignals(False)

    def _restart_camera_worker(self, index: int) -> None:
        """Restarts one camera worker so an AI toggle applies immediately."""
        if index >= len(self._workers):
            return
        old = self._workers[index]
        if old is not None and old.isRunning():
            old.stop()
            old.wait(5000)
        camera = self._cameras[index]
        view = self._grid_views[index]
        if not camera.enabled:
            view.set_status("Disabled in settings", theme.TEXT_FAINT)
            return
        worker = CameraWorker(index, camera, self.config, parent=self)
        worker.frame_changed.connect(self._on_frame)
        worker.detections_changed.connect(self._on_detections)
        worker.events_changed.connect(self._on_events)
        worker.crossing_changed.connect(self._on_crossing)
        worker.event_created.connect(self._on_event)
        worker.status_changed.connect(self._on_camera_status)
        worker.error_raised.connect(self._on_worker_error)
        worker.stream_finished.connect(self._on_stream_finished)
        self._workers[index] = worker
        worker.start()

    # --- selected camera territory (test-compatible surface) ----------------
    @property
    def _selected_spec(self) -> CameraSpec:
        return self._cameras[self._selected_camera]

    @property
    def _territory_mode(self) -> str:
        return self._selected_spec.territory_mode

    @_territory_mode.setter
    def _territory_mode(self, value: str) -> None:
        self._selected_spec.territory_mode = value

    @property
    def _geofence_points(self) -> List[Tuple[float, float]]:
        return self._selected_spec.territory_points

    @_geofence_points.setter
    def _geofence_points(self, value: List[Tuple[float, float]]) -> None:
        self._selected_spec.territory_points = list(value)

    @property
    def _line_points(self) -> List[Tuple[float, float]]:
        return self._selected_spec.territory_line

    @_line_points.setter
    def _line_points(self, value: List[Tuple[float, float]]) -> None:
        self._selected_spec.territory_line = list(value)

    def _territory_index(self) -> int:
        return {"none": 0, "area": 1, "line": 2}.get(self._territory_mode, 0)

    def _territory_hint_text(self) -> str:
        name = self._selected_spec.name
        if self._territory_mode == "area":
            return f"Area mode · drawing on '{name}'"
        if self._territory_mode == "line":
            return f"Line mode · drawing on '{name}'"
        return f"Territory: None · alerts anywhere on '{name}'"

    # --- territory drawing ---------------------------------------------------
    def _draw_button_text(self) -> str:
        if self._geofence_drawing:
            return "Finish Territory"
        if self._territory_mode == "area":
            return "Mark Territory (Area)"
        if self._territory_mode == "line":
            return "Mark Territory (Line)"
        return "Mark Territory"

    def _on_territory_mode_changed(self, index: int) -> None:
        self._geofence_drawing = False
        self._pending_points = []
        self._territory_mode = {0: "none", 1: "area", 2: "line"}.get(index, "none")
        self._apply_territory_view()
        self.draw_button.setText(self._draw_button_text())
        if self._territory_mode != "none":
            self._set_status(
                f"{self._territory_mode.upper()} mode selected — switch to Monitor and click the camera feed, then press Finish"
            )

    def _on_toggle_territory(self) -> None:
        if self._territory_mode == "none":
            QMessageBox.information(
                self, "Territory", "Choose 'Area' or 'Line' from the Territory dropdown first."
            )
            return
        if not self._geofence_drawing:
            self._geofence_drawing = True
            self._pending_points = []
            view = self._grid_views[self._selected_camera]
            view.set_pending_points([])
            if self._territory_mode == "line":
                self.draw_button.setText("Click 2 points on the feed")
                self._set_status(f"Click 2 points on '{self._selected_spec.name}' to draw the crossing line")
            else:
                self.draw_button.setText("Finish Territory (3+ points)")
                self._set_status(
                    f"Click 3+ points around your territory on '{self._selected_spec.name}', then press Finish"
                )
            return
        self._finish_drawing()

    def _finish_drawing(self) -> None:
        self._geofence_drawing = False
        if self._territory_mode == "area":
            if len(self._pending_points) >= 3:
                self._geofence_points = list(self._pending_points)
                self._apply_territory_view()
                self._set_status(
                    f"Territory saved on '{self._selected_spec.name}' — {len(self._pending_points)} points. Press Save Settings"
                )
            else:
                self._apply_territory_view()
                self._set_status("Territory drawing cancelled (need 3+ points)")
        else:
            self._set_status("Territory drawing cancelled")
        self.draw_button.setText(self._draw_button_text())

    def _on_point_clicked(self, x: float, y: float) -> None:
        if not self._geofence_drawing:
            return
        view = self._grid_views[self._selected_camera]
        if self._territory_mode == "line":
            if len(self._pending_points) >= 2:
                return
            self._pending_points.append((round(x), round(y)))
            view.set_pending_points(self._pending_points)
            if len(self._pending_points) == 2:
                self._line_points = list(self._pending_points)
                self._geofence_drawing = False
                self._apply_territory_view()
                self._set_status(
                    f"Crossing line saved on '{self._selected_spec.name}'. Press Save Settings"
                )
            return

        if len(self._pending_points) >= MAX_AREA_POINTS:
            return
        self._pending_points.append((round(x), round(y)))
        view.set_pending_points(self._pending_points)
        if len(self._pending_points) >= 3:
            view.set_territory("area", self._pending_points, self._selected_spec.territory_line)

    def _on_clear_territory(self) -> None:
        self._geofence_drawing = False
        self._pending_points = []
        self._territory_mode = "none"
        self._geofence_points = []
        self._line_points = []
        self.territory_combo.setCurrentIndex(0)
        self._apply_territory_view()
        self.draw_button.setText(self._draw_button_text())
        self._set_status(f"Territory cleared on '{self._selected_spec.name}' — alerts anywhere")

    # --- settings apply ------------------------------------------------------
    def _read_settings(self) -> bool:
        """Reads every settings widget into self.config / self._cameras."""
        self.config.night_window_enabled = self.night_enabled_check.isChecked()
        self.config.night_start = self.night_start_edit.time().toString("HH:mm")
        self.config.night_end = self.night_end_edit.time().toString("HH:mm")

        self.config.alert_channel = {0: "log", 1: "whatsapp", 2: "whatsapp_cloud"}[
            self.channel_combo.currentIndex()
        ]
        self.config.whatsapp_number = self.number_edit.text().strip()
        self.config.whatsapp_cloud_phone_id = self.cloud_phone_id_edit.text().strip()
        self.config.whatsapp_cloud_token = self.cloud_token_edit.text().strip()
        self.config.whatsapp_cloud_template = self.cloud_template_edit.text().strip()

        self.config.analyze_fps = float(self.fps_spin.value())
        self.config.confidence_threshold = self.confidence_spin.value()
        self.config.debounce_required_seconds = self.required_spin.value()
        self.config.debounce_cooldown_seconds = float(self.cooldown_spin.value())

        self.config.fire_smoke_enabled = self.fire_smoke_check.isChecked()
        self.config.fire_smoke_interval_sec = self.fire_smoke_interval_spin.value()
        self.config.weapon_refine_enabled = self.weapon_refine_check.isChecked()
        self.config.refine_confidence_threshold = self.refine_confidence_spin.value()
        self.config.max_refine_boxes = self.max_refine_spin.value()
        self.config.fire_smoke_required_seconds = self.fire_required_spin.value()
        self.config.fire_smoke_cooldown_seconds = float(self.fire_cooldown_spin.value())
        self.config.loiter_seconds = float(self.loiter_spin.value())
        self.config.loiter_cooldown_seconds = float(self.loiter_cooldown_spin.value())

        for index, form in enumerate(self._camera_forms):
            camera = self._cameras[index]
            camera.name = form["name"].text().strip() or f"Camera {index + 1}"
            camera.source = form["source"].text().strip()
            camera.ai_enabled = form["ai"].isChecked()
            camera.enabled = form["enabled"].isChecked()

        if not any(camera.enabled for camera in self._cameras):
            QMessageBox.warning(self, "No cameras", "At least one camera must be enabled.")
            return False
        if any(not camera.source for camera in self._cameras if camera.enabled):
            QMessageBox.warning(self, "Missing source", "Every enabled camera needs a video source.")
            return False

        for camera in self._cameras:
            if not (camera.enabled and camera.ai_enabled):
                continue
            if camera.territory_mode == "area" and len(camera.territory_points) < 3:
                QMessageBox.warning(
                    self,
                    "Territory needed",
                    f"'{camera.name}' uses Area territory but has fewer than 3 points. "
                    "Draw it on its feed (Monitor) or set territory to None.",
                )
                return False
            if camera.territory_mode == "line" and len(camera.territory_line) != 2:
                QMessageBox.warning(
                    self,
                    "Territory needed",
                    f"'{camera.name}' uses Line territory but needs exactly 2 points. "
                    "Draw it on its feed (Monitor) or set territory to None.",
                )
                return False

        if self.config.alert_channel in ("whatsapp", "whatsapp_cloud") and not self.config.whatsapp_number:
            QMessageBox.warning(
                self,
                "WhatsApp number missing",
                "WhatsApp alerts need a recipient number with country code, e.g. +9198xxxxxxxx.",
            )
            return False
        if self.config.alert_channel == "whatsapp_cloud" and (
            not self.config.whatsapp_cloud_phone_id
            or not self.config.whatsapp_cloud_token
            or not self.config.whatsapp_cloud_template
        ):
            QMessageBox.warning(
                self,
                "Cloud WhatsApp settings missing",
                "WhatsApp Cloud alerts need the phone id, access token and template name.",
            )
            return False

        if self._cameras:
            self.config.source = self._cameras[0].source
        return True

    def _apply_settings(self) -> bool:
        ok = self._read_settings()
        if ok:
            self._rebuild_grid()
        return ok

    def _on_save_settings(self) -> None:
        if not self._apply_settings():
            return
        try:
            save_config(self.config)
            self._set_status("Settings saved")
        except OSError as error:
            QMessageBox.critical(self, "Save failed", f"Could not save settings: {error}")

    # --- monitoring ----------------------------------------------------------
    def set_tray(self, tray) -> None:
        self._tray = tray

    def _maybe_autostart_monitoring(self) -> None:
        # A CCTV monitor should "just work": with a valid license the feed
        # starts as soon as the app opens (auto_monitor), and --autostart
        # additionally hides it to the tray. Tests build MainWindow directly
        # (auto_monitor defaults False) so they never auto-connect to cameras.
        if self._license.valid and (self._autostart or self._auto_monitor):
            self._start_monitoring()

    def _on_start_stop(self) -> None:
        if self._monitoring:
            self._stop_monitoring()
        else:
            self._start_monitoring()

    def _start_monitoring(self) -> None:
        if not self._license.valid:
            QMessageBox.warning(self, "License", f"License required: {self._license.reason}")
            return
        if not self._apply_settings():
            return
        try:
            save_config(self.config)
        except OSError as _save_err:
            logger.warning("Could not save config: %s — monitoring will still start.", _save_err)

        self._stop_workers()
        self._workers = [None] * len(self._cameras)
        for index, camera in enumerate(self._cameras):
            view = self._grid_views[index]
            if not camera.enabled:
                view.set_status("Disabled in settings", theme.TEXT_FAINT)
                continue
            worker = CameraWorker(index, camera, self.config, parent=self)
            worker.frame_changed.connect(self._on_frame)
            worker.detections_changed.connect(self._on_detections)
            worker.events_changed.connect(self._on_events)
            worker.crossing_changed.connect(self._on_crossing)
            worker.event_created.connect(self._on_event)
            worker.status_changed.connect(self._on_camera_status)
            worker.error_raised.connect(self._on_worker_error)
            worker.stream_finished.connect(self._on_stream_finished)
            self._workers[index] = worker
            worker.start()
        self._set_running(True)

    def _stop_workers(self) -> None:
        for worker in self._workers:
            if worker is not None and worker.isRunning():
                worker.stop()
                worker.wait(5000)
        self._workers = []

    def _stop_monitoring(self) -> None:
        self._stop_workers()
        for view in self._grid_views:
            view.set_status("Monitoring stopped", theme.TEXT_FAINT)
        self._set_running(False)
        self._set_status("Monitoring stopped")

    def _set_running(self, running: bool) -> None:
        self._monitoring = running
        self.start_button.setText("Stop Monitoring" if running else "Start Monitoring")
        self.nav_settings.setEnabled(not running)
        self.territory_combo.setEnabled(not running)
        self.draw_button.setEnabled(not running)
        self.clear_button.setEnabled(not running)

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message if len(message) <= 70 else message[:67] + "...")
        logger.info("UI status: %s", message)

    # --- worker slots --------------------------------------------------------
    def _set_fullscreen_frame(self, index: int, frame) -> None:
        if self._fullscreen_view is not None and self._fullscreen_index == index:
            self._fullscreen_view.set_frame(frame)

    def _on_frame(self, index: int, frame) -> None:
        self._grid_views[index].set_frame(frame)
        self._set_fullscreen_frame(index, frame)

    def _on_detections(self, index: int, detections) -> None:
        self._grid_views[index].set_detections(detections)
        if self._fullscreen_view is not None and self._fullscreen_index == index:
            self._fullscreen_view.set_detections(detections)

    def _on_events(self, index: int, events) -> None:
        threat = ""
        if events:
            priority = ["WEAPON_THREAT", "FIRE", "SMOKE", "LOITERING"]
            threat = next(
                (event.event_type for event in events if event.event_type in priority),
                "",
            )
        self._grid_views[index].set_active_threat(threat)
        if self._fullscreen_view is not None and self._fullscreen_index == index:
            self._fullscreen_view.set_active_threat(threat)

    def _on_crossing(self, index: int, entered: int, exited: int) -> None:
        self._grid_views[index].set_counters(entered, exited)
        if self._fullscreen_view is not None and self._fullscreen_index == index:
            self._fullscreen_view.set_counters(entered, exited)

    def _on_run_verification(self) -> None:
        if self._verify_worker is not None and self._verify_worker.isRunning():
            return
        self.verify_result_label.setText("Verifying models... this may take a minute.")
        self.verify_button.setEnabled(False)
        worker = VerificationWorker(self.config, parent=self)
        worker.verification_finished.connect(self._on_verification_finished)
        worker.verification_failed.connect(self._on_verification_failed)
        worker.finished.connect(lambda: setattr(self, "_verify_worker", None))
        self._verify_worker = worker
        worker.start()

    def _on_verification_finished(self, summary) -> None:
        self.verify_button.setEnabled(True)
        lines = [f"Model verification (report: {summary.report_path})"]
        for entry in summary.per_class:
            marker = "PASS" if entry.passed else "FAIL"
            lines.append(
                f"  {entry.object_type}: recall {entry.recall:.0%} (min {entry.min_recall:.0%}) {marker}"
            )
        passed = "PASS" if summary.passed else "FAIL"
        self.verify_result_label.setText("\n".join(lines) + f"\nOverall: {passed}")
        color = theme.GREEN if summary.passed else theme.RED
        self.verify_result_label.setStyleSheet(f"color: {color};")

    def _on_verification_failed(self, message: str) -> None:
        self.verify_button.setEnabled(True)
        self.verify_result_label.setText(message)
        self.verify_result_label.setStyleSheet(f"color: {theme.RED};")

    def _on_camera_status(self, index: int, message: str) -> None:
        self._grid_views[index].set_status(message, theme.GREEN)
        if self._fullscreen_view is not None and self._fullscreen_index == index:
            self._fullscreen_view.set_status(message, theme.GREEN)

    def _on_fullscreen(self, index: int) -> None:
        if self._fullscreen_dialog is not None:
            return
        if index >= len(self._cameras):
            return
        dialog = QDialog(self)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowType.FramelessWindowHint)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        view = CameraView(index, self._cameras[index].name, dialog)
        view.set_ai_enabled(self._cameras[index].ai_enabled)
        view.set_connected(False)
        camera = self._cameras[index]
        view.set_territory(camera.territory_mode, camera.territory_points, camera.territory_line)
        layout.addWidget(view)
        dialog.setWindowTitle(f"{self._cameras[index].name} — NightWatch")
        dialog.showFullScreen()
        self._fullscreen_dialog = dialog
        self._fullscreen_view = view
        self._fullscreen_index = index
        dialog.finished.connect(lambda _: self._clear_fullscreen())

    def _clear_fullscreen(self) -> None:
        self._fullscreen_dialog = None
        self._fullscreen_view = None
        self._fullscreen_index = -1

    def _on_snapshot(self) -> None:
        index = self._selected_camera
        view = self._grid_views[index]
        path = view.snapshot(str(self.config.snapshots_directory))
        if path is None:
            self._set_status("No picture to save yet - wait for the camera feed.")
            return
        name = self._cameras[index].name
        self.event_log.appendPlainText(f"[Snapshot] {name} -> {path}")
        self._set_status(f"Snapshot saved: {path}")
        if self._tray is not None:
            self._tray.showMessage("NightWatch", f"Snapshot saved: {path}")

    def _on_event(self, index: int, event: SecurityEvent) -> None:
        stamp = datetime.fromtimestamp(event.timestamp).strftime("%H:%M:%S")
        name = self._cameras[index].name
        self.event_log.appendPlainText(f"[{stamp}] {name} · {event.severity} {event.event_type} - {event.message}")
        if event.evidence_path:
            self.event_log.appendPlainText(f"    snapshot: {event.evidence_path}")
        self._grid_views[index].set_status(f"ALERT: {event.event_type}", theme.RED)
        self._set_status(f"ALERT on {name}: {event.event_type} ({event.severity})")

    def _on_worker_error(self, index: int, message: str) -> None:
        name = self._cameras[index].name
        self.event_log.appendPlainText(f"ERROR [{name}]: {message}")
        self._grid_views[index].set_status(message, theme.RED)
        self._grid_views[index].set_connected(False)
        self._set_status(message)

    def _on_stream_finished(self, index: int) -> None:
        if not self._monitoring:
            return
        self._grid_views[index].set_status("End of stream", theme.AMBER)
        if not any(
            worker is not None and worker.isRunning() for worker in self._workers
        ):
            self._set_running(False)
            self._set_status("Monitoring stopped (all streams ended)")

    # --- license -------------------------------------------------------------
    def _on_enter_license(self) -> None:
        key, ok = QInputDialog.getText(self, "NightWatch license", "Paste your license key:")
        if not ok or not key.strip():
            return
        store = build_license_store(self.config)
        store.save_key(key.strip())
        self._license = store.status()
        self._apply_license_state()
        if self._license.valid:
            QMessageBox.information(self, "License", "License accepted.")
        else:
            QMessageBox.warning(self, "License", f"License rejected: {self._license.reason}")

    def _on_copy_device_code(self) -> None:
        device_id = get_device_id()
        QApplication.clipboard().setText(device_id)
        QMessageBox.information(
            self,
            "Device code copied",
            f"Your device code is {device_id}.\n\n"
            "Send this code to your vendor with your payment to get a renewal key.",
        )

    def _apply_license_state(self) -> None:
        info = self._license
        self.start_button.setEnabled(info.valid)
        if info.valid:
            expiry = info.expires_on.isoformat() if info.expires_on is not None else "unknown"
            if info.within_grace:
                text = f"Expired — grace ({info.days_left}d left)"
                color = theme.AMBER
            elif info.days_left is not None and info.days_left <= 7:
                text = f"Expires in {info.days_left}d — renew"
                color = theme.AMBER
            else:
                text = f"Valid — {expiry}"
                color = theme.GREEN
        else:
            text = f"License invalid: {info.reason}"
            color = theme.RED
        self.license_label.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600;")
        self.license_label.setText(text)
        if hasattr(self, "settings_license_label"):
            self.settings_license_label.setStyleSheet(f"color: {color};")
            self.settings_license_label.setText(text)

    # --- lifecycle -----------------------------------------------------------
    def quit_app(self) -> None:
        self._autostart = False
        self._stop_workers()
        QApplication.instance().quit()

    def closeEvent(self, event) -> None:
        if self._autostart and self._tray is not None:
            event.ignore()
            self.hide()
            self._set_status("Monitoring continues — NightWatch is in the system tray")
            return
        self._stop_workers()
        super().closeEvent(event)
