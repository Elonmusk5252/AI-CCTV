"""CameraView: one feed tile in the multi-camera monitoring grid.

Draws the camera frame with territory + detection overlays, a camera name bar,
an AI status chip and a selection ring. Clicking the tile emits a point (in
frame pixel coordinates) so the shopkeeper can draw the territory directly on
the feed.
"""

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import QWidget

from app.ui import theme
from app.vision.detector import FIRE_TYPE, PERSON_TYPE, SMOKE_TYPE, WEAPON_TYPE, Detection
from app.vision.yolo_detector import VEHICLE_TYPES

MAX_AREA_POINTS = 10

_OVERLAY_TARGET = "TERRITORY"
_OVERLAY_LINE = "CROSSING LINE"

_DETECTION_COLORS = {
    WEAPON_TYPE: theme.RED,
    FIRE_TYPE: theme.AMBER,
    SMOKE_TYPE: theme.SMOKE,
    PERSON_TYPE: theme.GREEN,
}
# Vehicles are information, not threats: a cool blue so they read differently
# from the person/threat colours at a glance.
_DETECTION_COLORS.update({vehicle: theme.CYAN for vehicle in VEHICLE_TYPES})
_DEFAULT_COLOR = theme.GREEN

_THREAT_COLORS = {
    "FIRE": theme.RED,
    "SMOKE": theme.AMBER,
    "WEAPON_THREAT": theme.RED,
    "LOITERING": theme.AMBER,
}


class CameraView(QWidget):
    """A single live camera tile with overlays and selection support."""

    point_clicked = pyqtSignal(int, float, float)   # (camera_index, x, y) frame px
    camera_selected = pyqtSignal(int)
    ai_toggled = pyqtSignal(int)                    # camera_index
    fullscreen_requested = pyqtSignal(int)          # camera_index

    def __init__(self, camera_index: int, name: str, parent=None) -> None:
        super().__init__(parent)
        self.camera_index = camera_index
        self._name = name
        self._ai_enabled = True
        self._selected = False
        self._connected = False
        self._status_text = ""
        self._status_color = theme.TEXT_FAINT

        self._frame: Optional[QImage] = None
        self._pixmap: Optional[QPixmap] = None
        self._detections: List[Detection] = []
        self._territory_mode: str = "none"
        self._geofence: List[Tuple[float, float]] = []
        self._line: List[Tuple[float, float]] = []
        self._pending: List[Tuple[float, float]] = []

        self._active_threat = ""
        self._entered = 0
        self._exited = 0
        self._frames_since_tick = 0
        self._display_fps = 0.0

        self._scale = 1.0
        self._offset_x = 0.0
        self._offset_y = 0.0

        self.setMinimumSize(280, 200)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._on_clock_tick)
        self._clock.start()

    # --- public setters -----------------------------------------------------
    def set_name(self, name: str) -> None:
        self._name = name
        self.update()

    def set_ai_enabled(self, enabled: bool) -> None:
        self._ai_enabled = enabled
        self.update()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def set_status(self, text: str = "", color: str = theme.TEXT_FAINT) -> None:
        self._status_text = text
        self._status_color = color
        self.update()

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self.update()

    def set_frame(self, image: QImage) -> None:
        # The worker converts each BGR frame to an owned QImage copy in its own
        # thread and emits that; the GUI thread never calls into cv2. The QImage
        # is an owned, independent copy, so converting it to a QPixmap here
        # (pure Qt work) is safe while the worker reads the next frame. No lock
        # is needed on the GUI side: a locked paint skip here made display-only
        # feeds flicker (frame / black alternating), and the original crash the
        # lock was meant to prevent was root-caused to a float width passed to
        # QFontMetrics.elidedText - not an FFmpeg/Qt memory race.
        if image.isNull():
            return
        self._frame = image
        self._pixmap = QPixmap.fromImage(image)
        self._connected = True
        self._frames_since_tick += 1
        self.update()

    def set_detections(self, detections: List[Detection]) -> None:
        self._detections = list(detections)
        self.update()

    def set_active_threat(self, threat_text: str) -> None:
        """Sets/clears the red/amber threat badge on the tile ('' to clear)."""
        self._active_threat = threat_text
        self.update()

    def set_counters(self, entered: int, exited: int) -> None:
        self._entered = entered
        self._exited = exited
        self.update()

    def set_territory(self, mode: str, points: List[Tuple[float, float]], line: List[Tuple[float, float]]) -> None:
        self._territory_mode = mode
        self._geofence = list(points)
        self._line = list(line)
        self.update()

    def set_pending_points(self, points: List[Tuple[float, float]]) -> None:
        self._pending = list(points)
        self.update()

    def clear_frame(self) -> None:
        self._frame = None
        self._pixmap = None
        self._detections = []
        self._pending = []
        self._active_threat = ""
        self._entered = 0
        self._exited = 0
        self._display_fps = 0.0
        self._connected = False
        self.update()

    def snapshot(self, directory: str) -> Optional[str]:
        """Saves the current frame to ``directory`` and returns the file path.

        Returns None when there is no frame yet. Runs in the GUI thread; the
        QImage is an owned copy so it is safe to save.
        """
        if self._frame is None or self._frame.isNull():
            return None
        image = self._frame
        base = (self._name or f"Camera {self.camera_index + 1}").strip() or "camera"
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in base).replace(" ", "_")
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{safe}_{datetime.now():%Y%m%d_%H%M%S}.png"
        return str(path) if image.save(str(path)) else None

    def _on_clock_tick(self) -> None:
        self._display_fps = self._frames_since_tick
        self._frames_since_tick = 0
        if self._connected and self._frame is not None and not self._frame.isNull():
            self.update()
    # --- geometry -----------------------------------------------------------
    def _update_transform(self) -> None:
        if self._frame is None or self._frame.isNull():
            return
        frame_w = self._frame.width()
        frame_h = self._frame.height()
        scale = min(self.width() / frame_w, self.height() / frame_h)
        self._scale = scale
        self._offset_x = (self.width() - frame_w * scale) / 2.0
        self._offset_y = (self.height() - frame_h * scale) / 2.0

    def _to_frame_coords(self, position: QPointF) -> Optional[Tuple[float, float]]:
        if self._frame is None or self._frame.isNull():
            return None
        frame_x = (position.x() - self._offset_x) / self._scale
        frame_y = (position.y() - self._offset_y) / self._scale
        frame_w = self._frame.width()
        frame_h = self._frame.height()
        if not (0 <= frame_x <= frame_w and 0 <= frame_y <= frame_h):
            return None
        return frame_x, frame_y

    def _scaled(self, x: float, y: float) -> QPointF:
        return QPointF(self._offset_x + x * self._scale, self._offset_y + y * self._scale)

    # --- events -------------------------------------------------------------
    def _chip_geometry(self) -> QRectF:
        """The AI ON/OFF chip rect (top-right), clickable."""
        chip_text = "AI ON" if self._ai_enabled else "AI OFF"
        metrics = QFontMetrics(theme.font(11, QFont.Weight.Bold))
        width = metrics.horizontalAdvance(chip_text) + 20
        return QRectF(self.width() - width - 10, 10, width, 24)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if self._chip_geometry().contains(event.position()):
            self.camera_selected.emit(self.camera_index)
            self.ai_toggled.emit(self.camera_index)
            return
        self.camera_selected.emit(self.camera_index)
        coords = self._to_frame_coords(event.position())
        if coords is not None:
            self.point_clicked.emit(self.camera_index, coords[0], coords[1])

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.fullscreen_requested.emit(self.camera_index)
            return
        super().mouseDoubleClickEvent(event)

    # --- painting -----------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0A0D14"))

        self._update_transform()
        if self._frame is not None and not self._frame.isNull():
            self._paint_frame(painter)
            self._draw_overlays(painter)
            self._draw_timestamp(painter)
        else:
            self._paint_placeholder(painter)

        self._paint_chrome(painter)
        self._paint_selection_ring(painter)
        painter.end()

    def _frame_to_pixmap(self) -> Optional[QPixmap]:
        # The QPixmap is built in set_frame on the GUI thread; here we just use
        # it. Painting is a pure blit of an already-allocated pixmap, so it
        # makes no new frame allocations that could race OpenCV/FFmpeg.
        if self._pixmap is None or self._pixmap.isNull():
            return None
        return self._pixmap

    def _paint_frame(self, painter: QPainter) -> None:
        # Pure blit of the QPixmap that set_frame built on the GUI thread. No
        # lock: the pixmap is an immutable, owned copy, so painting it never
        # overlaps OpenCV/FFmpeg work in a worker thread. A try-lock here made
        # display-only feeds flicker (frame / black alternating), and the crash
        # the lock was meant to prevent was root-caused to a float width passed
        # to QFontMetrics.elidedText - not an FFmpeg/Qt memory race.
        pixmap = self._frame_to_pixmap()
        if pixmap is None:
            return
        target = QRectF(
            self._offset_x,
            self._offset_y,
            pixmap.width() * self._scale,
            pixmap.height() * self._scale,
        )
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))

    def _paint_placeholder(self, painter: QPainter) -> None:
        # The camera name lives in the pill (top-left) - do NOT repeat it in the
        # center, or the text overlaps the status line on small tiles.
        if self._ai_enabled:
            main, sub = "No video feed", "Waiting for camera..."
        else:
            main, sub = "AI off - live view", "AI disabled for this camera"
        painter.setFont(theme.font(13, QFont.Weight.Bold))
        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(self.rect().adjusted(0, -12, 0, 0), Qt.AlignmentFlag.AlignCenter, main)
        painter.setFont(theme.font(10))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(self.rect().adjusted(0, 10, 0, 0), Qt.AlignmentFlag.AlignCenter, sub)

    def _draw_overlays(self, painter: QPainter) -> None:
        if self._territory_mode == "area" and len(self._geofence) >= 3:
            polygon = QPolygonF([self._scaled(x, y) for x, y in self._geofence])
            painter.setPen(QPen(QColor(theme.CYAN), 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(0, 212, 191, 36))
            painter.drawPolygon(polygon)
            self._draw_caption(painter, polygon.boundingRect().topLeft(), _OVERLAY_TARGET, theme.CYAN)

        if self._territory_mode == "line" and len(self._line) >= 2:
            start = self._scaled(self._line[0][0], self._line[0][1])
            end = self._scaled(self._line[1][0], self._line[1][1])
            painter.setPen(QPen(QColor(theme.AMBER), 3, Qt.PenStyle.SolidLine))
            painter.drawLine(start, end)
            painter.setBrush(QColor(theme.AMBER))
            painter.drawEllipse(start, 4, 4)
            painter.drawEllipse(end, 4, 4)
            self._draw_caption(painter, QPointF(start.x(), start.y() - 20), _OVERLAY_LINE, theme.AMBER)

        if self._pending:
            points = [self._scaled(x, y) for x, y in self._pending]
            painter.setPen(QPen(QColor(theme.ACCENT), 2))
            painter.setBrush(QColor(theme.ACCENT))
            for point in points:
                painter.drawEllipse(point, 4, 4)
            if len(points) >= 2:
                painter.drawPolyline(points)

        for detection in self._detections:
            self._draw_detection(painter, detection)

        if self._active_threat:
            self._draw_threat_badge(painter)
        if self._entered or self._exited:
            self._draw_counters(painter)

    def _draw_detection(self, painter: QPainter, detection: Detection) -> None:
        x1, y1, x2, y2 = detection.bbox
        top_left = self._scaled(x1, y1)
        size = QPointF((x2 - x1) * self._scale, (y2 - y1) * self._scale)
        box = QRectF(top_left.x(), top_left.y(), size.x(), size.y())
        color = QColor(_DETECTION_COLORS.get(detection.type, _DEFAULT_COLOR))
        painter.setPen(QPen(color, 2))
        painter.drawRect(box)
        label = f"{detection.type} {detection.confidence:.0%}"
        text_rect = QRectF(box.x(), max(box.y() - 20, 0.0), 150, 18)
        painter.setFont(theme.font(11, QFont.Weight.Bold))
        painter.setPen(color)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft, label)

    def _draw_threat_badge(self, painter: QPainter) -> None:
        text = self._active_threat
        color = QColor(_THREAT_COLORS.get(text, theme.RED))
        metrics = QFontMetrics(theme.font(11, QFont.Weight.Bold))
        width = metrics.horizontalAdvance(text) + 24
        height = 22
        rect = QRectF((self.width() - width) / 2, 10, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 160))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setPen(color)
        painter.setFont(theme.font(11, QFont.Weight.Bold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_counters(self, painter: QPainter) -> None:
        text = f"IN {self._entered}  OUT {self._exited}"
        metrics = QFontMetrics(theme.font(11, QFont.Weight.Bold))
        width = metrics.horizontalAdvance(text) + 24
        height = 22
        rect = QRectF((self.width() - width) / 2, self.height() - height - 10, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 160))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setFont(theme.font(11, QFont.Weight.Bold))
        painter.setPen(QColor(theme.CYAN))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_caption(self, painter: QPainter, origin: QPointF, text: str, color: str) -> None:
        painter.setFont(theme.font(10, QFont.Weight.Bold))
        painter.setPen(QColor(color))
        rect = QRectF(origin.x(), max(origin.y() - 16, 2.0), 140, 16)
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeft, text)

    def _draw_timestamp(self, painter: QPainter) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
        fps_text = f" · {self._display_fps:.0f} fps" if self._display_fps > 0 else ""
        text = stamp + fps_text
        metrics = QFontMetrics(theme.font(13, QFont.Weight.Bold))
        width = metrics.horizontalAdvance(text) + 16
        height = 22
        rect = QRectF(self.width() - width - 10, self.height() - height - 10, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setFont(theme.font(13, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_chrome(self, painter: QPainter) -> None:
        # Name pill (top-left). Width adapts to the text and never crosses the
        # AI chip; long names are elided.
        name = self._name if self._name else f"Camera {self.camera_index + 1}"
        chip_rect = self._chip_geometry()
        name_font = theme.font(12, QFont.Weight.Bold)
        metrics = QFontMetrics(name_font)
        max_pill_width = max(int(chip_rect.left()) - 22, 60)
        pill_width = min(metrics.horizontalAdvance(name) + 26, max_pill_width, self.width() - 20)
        name_rect = QRectF(10, 10, pill_width, 24)
        elided = metrics.elidedText(name, Qt.TextElideMode.ElideRight, pill_width - 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 140))
        painter.drawRoundedRect(name_rect, 6, 6)
        painter.setFont(name_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            name_rect.adjusted(8, 3, -8, -3), Qt.AlignmentFlag.AlignVCenter, elided
        )

        # AI status chip (top-right) - clickable.
        chip_text = "AI ON" if self._ai_enabled else "AI OFF"
        chip_color = QColor(theme.GREEN_DARK) if self._ai_enabled else QColor("#3A4154")
        chip_font = theme.font(11, QFont.Weight.Bold)
        chip_metrics = QFontMetrics(chip_font)
        painter.setBrush(chip_color)
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawRoundedRect(chip_rect, 6, 6)
        painter.setFont(chip_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            chip_rect.adjusted(0, 3, 0, -3), Qt.AlignmentFlag.AlignCenter, chip_text
        )

        # Status line (bottom-left), elided so it never overflows.
        if self._status_text:
            dot = QColor(self._status_color)
            painter.setBrush(dot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(14, self.height() - 18), 4, 4)
            status_rect = QRectF(24, self.height() - 30, self.width() - 40, 24)
            status_metrics = QFontMetrics(theme.font(10))
            elided_status = status_metrics.elidedText(
                self._status_text, Qt.TextElideMode.ElideRight, int(status_rect.width())
            )
            painter.setFont(theme.font(10))
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(status_rect, Qt.AlignmentFlag.AlignVCenter, elided_status)

    def _paint_selection_ring(self, painter: QPainter) -> None:
        if not self._selected:
            return
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.ACCENT), 2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
