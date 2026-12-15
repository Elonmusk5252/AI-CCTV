import logging
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app.ui import theme

if TYPE_CHECKING:
    from app.ui.main_window import MainWindow

logger = logging.getLogger(__name__)


def make_tray_icon() -> QIcon:
    """A small rounded "N" shield used for the tray icon."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor("transparent"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setPen(QPen(QColor(theme.ACCENT_DARK), 3))
    painter.setBrush(QColor(theme.ACCENT))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)

    painter.setFont(QFont(theme.FONT_FAMILY, 30, QFont.Weight.Bold))
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "N")
    painter.end()
    return QIcon(pixmap)


class TrayIcon(QSystemTrayIcon):
    """System tray icon used in autostart mode so monitoring keeps running."""

    def __init__(self, window: "MainWindow", parent=None) -> None:
        super().__init__(parent)
        self._window = window
        self.setIcon(make_tray_icon())
        self.setToolTip("NightWatch — AI CCTV Monitor")
        menu = QMenu()
        show_action = menu.addAction("Show NightWatch")
        show_action.triggered.connect(self._show_window)
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self._quit_app)
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _show_window(self) -> None:
        self._window.showNormal()
        self._window.raise_()
        self._window.activateWindow()

    def _quit_app(self) -> None:
        logger.info("Quit requested from tray")
        self._window.quit_app()

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_window()
