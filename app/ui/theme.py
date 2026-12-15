"""NightWatch visual theme: a professional dark UI (single source of truth).

All colors, fonts and widget styling live here so the app, the setup wizard and
any future screens look consistent.
"""

import sys
from pathlib import Path

from PyQt6.QtGui import QColor, QFont

# --- Palette -----------------------------------------------------------------
BG = "#0E1117"            # window background (deep, near-black navy)
BG_PANEL = "#161B26"      # panels / cards
BG_ELEVATED = "#1D2433"   # inputs, hover surfaces
BG_HOVER = "#222B3D"
BORDER = "#2A3346"
BORDER_FOCUS = "#4F8CFF"

TEXT = "#E6EAF2"
TEXT_MUTED = "#8A94A8"
TEXT_FAINT = "#5B6478"

ACCENT = "#4F8CFF"        # primary blue
ACCENT_HOVER = "#6B9DFF"
ACCENT_DARK = "#3B6FD9"
CYAN = "#2DD4BF"          # territory / highlight
GREEN = "#22C55E"
GREEN_DARK = "#15803D"
AMBER = "#F59E0B"
RED = "#EF4444"
RED_DARK = "#B91C1C"
SMOKE = "#94A3B8"          # smoke detections (neutral grey)

DANGER = "#F87171"
INFO = "#60A5FA"

FONT_FAMILY = "Segoe UI"


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal, family: str = FONT_FAMILY) -> QFont:
    font = QFont(family)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def _asset_url(name: str) -> str:
    """Absolute file path (forward slashes) for a bundled asset.

    Source or frozen build. A plain path (no file:// scheme, no URL-encoding)
    is required so Qt's stylesheet engine can load the image directly.
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / "_internal"):
            for sub in (candidate / "app" / "assets", candidate / "assets"):
                if (sub / name).exists():
                    return (sub / name).resolve().as_posix()
        return (exe_dir / "app" / "assets" / name).resolve().as_posix()
    root = Path(__file__).resolve().parents[2]
    return (root / "app" / "assets" / name).resolve().as_posix()


_CHECKBOX_CHECK_URL = _asset_url("checkbox-checked.png")


THEME_QSS = f"""
* {{
    font-family: "{FONT_FAMILY}";
    font-size: 13px;
    color: {TEXT};
}}

QMainWindow, QWidget {{
    background-color: {BG};
}}

QWidget#headerBar {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER};
}}

QLabel#brandTitle {{
    font-size: 18px;
    font-weight: 700;
    color: #FFFFFF;
}}

QLabel#brandSubtitle {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}

QLabel#sectionTitle {{
    font-size: 15px;
    font-weight: 700;
    color: #FFFFFF;
}}

QLabel#cardTitle {{
    font-size: 13px;
    font-weight: 700;
    color: {ACCENT};
}}

QLabel#muted {{ color: {TEXT_MUTED}; }}
QLabel#faint {{ color: {TEXT_FAINT}; }}

QPushButton {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {BG_HOVER};
    border-color: {BORDER_FOCUS};
}}

QPushButton:pressed {{
    background-color: {BG_PANEL};
}}

QPushButton:disabled {{
    color: {TEXT_FAINT};
    background-color: {BG_PANEL};
    border-color: {BORDER};
}}

QPushButton#primaryButton {{
    background-color: {ACCENT};
    border: none;
    color: #FFFFFF;
    font-weight: 700;
    padding: 9px 18px;
    border-radius: 8px;
}}

QPushButton#primaryButton:hover {{ background-color: {ACCENT_HOVER}; }}
QPushButton#primaryButton:disabled {{ background-color: {BG_ELEVATED}; color: {TEXT_FAINT}; }}

QPushButton#dangerButton {{
    background-color: transparent;
    border: 1px solid {RED_DARK};
    color: {DANGER};
}}

QPushButton#dangerButton:hover {{ background-color: #2A1418; }}

QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px solid {BORDER};
    color: {TEXT};
}}

QPushButton#ghostButton:hover {{ background-color: {BG_HOVER}; }}

QPushButton#navButton {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
    color: {TEXT_MUTED};
    font-weight: 600;
    padding: 8px 18px;
}}

QPushButton#navButton:hover {{ color: {TEXT}; background-color: {BG_HOVER}; }}

QPushButton#navButton:checked {{
    color: #FFFFFF;
    background-color: {BG_ELEVATED};
    border: 1px solid {ACCENT_DARK};
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QPlainTextEdit, QTextEdit {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
    selection-color: #FFFFFF;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTimeEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {BORDER_FOCUS};
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QDoubleSpinBox:disabled, QTimeEdit:disabled {{
    color: {TEXT_FAINT};
    background-color: {BG_PANEL};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DARK};
    selection-color: #FFFFFF;
    outline: 0;
}}

QCheckBox {{
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 2px solid {BORDER};
    background-color: {BG_ELEVATED};
}}

QCheckBox::indicator:hover {{ border-color: {BORDER_FOCUS}; }}

QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    image: url({_CHECKBOX_CHECK_URL});
}}

QCheckBox:disabled {{
    color: {TEXT_FAINT};
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 5px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 0;
}}

QScrollBar::handle:horizontal {{
    background: {BORDER};
    border-radius: 5px;
    min-width: 30px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

QFrame#card {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}

QFrame#eventPanel {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}

QPlainTextEdit {{
    background-color: {BG};
    font-family: "Consolas", monospace;
}}

QProgressBar {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    height: 18px;
    text-align: center;
    color: #FFFFFF;
    font-weight: 600;
}}

QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 7px;
}}

QSplitter::handle {{
    background-color: transparent;
    width: 8px;
}}

QMenu {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
}}

QMenu::item {{
    padding: 7px 22px;
    border-radius: 6px;
}}

QMenu::item:selected {{
    background-color: {ACCENT_DARK};
    color: #FFFFFF;
}}

QToolTip {{
    background-color: {BG_ELEVATED};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 6px 8px;
    border-radius: 6px;
}}

QStatusBar {{ background-color: {BG_PANEL}; border-top: 1px solid {BORDER}; }}

QMessageBox {{
    background-color: {BG_PANEL};
}}

QMessageBox QLabel {{ color: {TEXT}; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_MUTED};
    padding: 8px 20px;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: #FFFFFF;
    border-bottom: 2px solid {ACCENT};
}}
"""


def apply_theme(app) -> None:
    """Apply the NightWatch theme to a QApplication (also used by the installer)."""
    app.setStyleSheet(THEME_QSS)


def chip_color(ai_enabled: bool) -> QColor:
    return QColor(GREEN) if ai_enabled else QColor(TEXT_FAINT)
