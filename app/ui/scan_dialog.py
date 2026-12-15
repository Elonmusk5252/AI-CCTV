"""ScanDialog: lets the shopkeeper find CCTV cameras on their network.

Runs the network scan in a background thread, shows discovered devices in a
table (with an editable RTSP URL per row), and lets the user add the selected
ones as new cameras.
"""

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.worker import NetworkScanWorker

logger = logging.getLogger(__name__)


class ScanDialog(QDialog):
    """Modal dialog for discovering cameras and choosing which to add."""

    cameras_selected = pyqtSignal(object)  # list[dict] {name, source}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scan Network for Cameras")
        self.resize(780, 460)
        self._results = []
        self._worker = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        intro = QLabel(
            "NightWatch will look for IP cameras / DVRs on your local network.\n"
            "Check the devices you want and press 'Add selected' - you can then "
            "edit the username, password and stream path of each RTSP URL in the "
            "Cameras settings."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        scan_row = QHBoxLayout()
        self.scan_button = QPushButton("Start Scan")
        self.scan_button.setObjectName("primaryButton")
        self.scan_button.clicked.connect(self._start_scan)
        scan_row.addWidget(self.scan_button)
        self.status_label = QLabel("Press Start Scan to look for cameras.")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        scan_row.addWidget(self.status_label, stretch=1)
        layout.addLayout(scan_row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Add", "IP Address", "Open Ports", "RTSP URL (edit credentials)"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, stretch=1)

        actions = QHBoxLayout()
        self.add_button = QPushButton("Add Selected as Cameras")
        self.add_button.setObjectName("primaryButton")
        self.add_button.setEnabled(False)
        self.add_button.clicked.connect(self._on_add_selected)
        cancel_button = QPushButton("Close")
        cancel_button.clicked.connect(self.reject)
        actions.addWidget(self.add_button)
        actions.addWidget(cancel_button)
        actions.addStretch(1)
        layout.addLayout(actions)

    # --- scan ---------------------------------------------------------------
    def _start_scan(self) -> None:
        self.scan_button.setEnabled(False)
        self.add_button.setEnabled(False)
        self.table.setRowCount(0)
        self.status_label.setText("Starting scan...")
        self._worker = NetworkScanWorker(self)
        self._worker.scan_progress.connect(self.status_label.setText)
        self._worker.scan_finished.connect(self._on_scan_finished)
        self._worker.scan_failed.connect(self._on_scan_failed)
        self._worker.start()

    def _on_scan_failed(self, message: str) -> None:
        self.scan_button.setEnabled(True)
        self.status_label.setText(message)

    def _on_scan_finished(self, results) -> None:
        self.scan_button.setEnabled(True)
        self._results = list(results)
        self.table.setRowCount(0)
        if not results:
            self.status_label.setText(
                "No cameras found. Check that the PC and cameras share the same "
                "network, then try again."
            )
            return

        for camera in results:
            row = self.table.rowCount()
            self.table.insertRow(row)

            check = QCheckBox()
            check.setChecked(True)
            self.table.setCellWidget(row, 0, _cell_box(check))

            self.table.setItem(row, 1, QTableWidgetItem(camera.ip))
            self.table.setItem(
                row, 2, QTableWidgetItem(", ".join(str(port) for port in camera.ports))
            )

            url_edit = QLineEdit(camera.rtsp_url)
            url_edit.setToolTip(
                "Add your camera's username and password, e.g. "
                "rtsp://user:password@IP:554/stream1"
            )
            self.table.setCellWidget(row, 3, _cell_box(url_edit))

        self.status_label.setText(
            f"Found {len(results)} device(s) with camera ports open. "
            "Tick the ones to add."
        )
        self.add_button.setEnabled(True)

    def _on_add_selected(self) -> None:
        selected = []
        for row in range(self.table.rowCount()):
            check = self.table.cellWidget(row, 0)
            if check is None or not check.isChecked():
                continue
            url_edit = self.table.cellWidget(row, 3)
            ip_item = self.table.item(row, 1)
            source = url_edit.text().strip() if url_edit is not None else ""
            ip = ip_item.text() if ip_item is not None else f"Camera {row + 1}"
            selected.append({"name": f"Camera at {ip}", "source": source})
        if selected:
            self.accept()
        self.cameras_selected.emit(selected)


def _cell_box(widget: QWidget) -> QWidget:
    """Wraps a widget so it fills its table cell without clipping."""
    wrapper = QWidget()
    layout = QHBoxLayout(wrapper)
    layout.setContentsMargins(4, 2, 4, 2)
    layout.addWidget(widget)
    return wrapper
