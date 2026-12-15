"""NightWatch Setup wizard (PyQt6, no external installer tooling needed).

Flow: Welcome -> EULA -> Privacy Policy -> Bond (all acceptance-gated) ->
Install options -> Installing -> Finish. Installation copies the built app
folder (dist\\NightWatch) to the chosen location, creates shortcuts and an
optional autostart entry, and records the accepted agreements on disk.

Run from source:  venv\\Scripts\\python.exe installer\\nightwatch_installer.py
Frozen build:     pyinstaller installer\\nightwatch_installer.spec --noconfirm
"""

import hashlib
import logging
import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

APP_NAME = "NightWatch"
APP_EXE = "NightWatch.exe"
PROGRAM_FOLDER = "NightWatch"

LOG_FILE = Path(os.environ.get("TEMP", ".")) / "nightwatch_setup.log"
logger = logging.getLogger("nightwatch_setup")

# Visual theme (mirrors app/ui/theme.py; kept self-contained so the frozen
# installer does not need to bundle the app package).
_BG = "#0E1117"
_BG_PANEL = "#161B26"
_BG_ELEVATED = "#1D2433"
_BG_HOVER = "#222B3D"
_BORDER = "#2A3346"
_TEXT = "#E6EAF2"
_TEXT_MUTED = "#8A94A8"
_ACCENT = "#4F8CFF"
_ACCENT_DARK = "#3B6FD9"
_GREEN = "#22C55E"


def _asset_url(name: str) -> str:
    """Absolute file path (forward slashes) for a bundled asset.

    Source or frozen build. A plain path (no file:// scheme, no URL-encoding)
    is required so Qt's stylesheet engine can load the image directly.
    """
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        exe_dir = Path(sys.executable).resolve().parent
        candidates = [Path(meipass) if meipass else exe_dir, exe_dir / "_internal"]
        for candidate in candidates:
            for sub in (candidate / "app" / "assets", candidate / "assets"):
                if (sub / name).exists():
                    return (sub / name).resolve().as_posix()
        return (exe_dir / "app" / "assets" / name).resolve().as_posix()
    root = Path(__file__).resolve().parents[1]
    return (root / "app" / "assets" / name).resolve().as_posix()


_CHECKBOX_CHECK_URL = _asset_url("checkbox-checked.png")

THEME_QSS = f"""
* {{
    font-family: "Segoe UI";
    font-size: 13px;
    color: {_TEXT};
}}
QWidget, QWizard, QWizardPage {{ background-color: {_BG}; }}
QLabel {{ background: transparent; }}
QLabel#welcomeTitle {{
    font-size: 22px; font-weight: 700; color: #FFFFFF;
}}
QLabel#welcomeSub {{
    font-size: 12px; color: {_TEXT_MUTED};
}}
QLabel#sectionLabel {{
    font-weight: 700; color: {_ACCENT}; padding-top: 6px;
}}
QLabel#muted {{ color: {_TEXT_MUTED}; }}
QFrame#card {{
    background-color: {_BG_PANEL};
    border: 1px solid {_BORDER};
    border-radius: 10px;
}}
QLineEdit, QPlainTextEdit {{
    background-color: {_BG_ELEVATED};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {_ACCENT};
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {_ACCENT}; }}
QPushButton {{
    background-color: {_BG_ELEVATED};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: {_BG_HOVER}; border-color: {_ACCENT}; }}
QPushButton:disabled {{ color: {_TEXT_MUTED}; background-color: {_BG_PANEL}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 5px;
    border: 2px solid {_BORDER}; background-color: {_BG_ELEVATED};
}}
QCheckBox::indicator:hover {{ border-color: {_ACCENT}; }}
QCheckBox::indicator:checked {{
    background-color: {_ACCENT}; border-color: {_ACCENT};
    image: url({_CHECKBOX_CHECK_URL});
}}
QProgressBar {{
    background-color: {_BG_ELEVATED};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    height: 18px;
    text-align: center;
    color: #FFFFFF;
    font-weight: 600;
}}
QProgressBar::chunk {{
    background-color: {_ACCENT}; border-radius: 7px;
}}
QMessageBox {{ background-color: {_BG_PANEL}; }}
"""


def _logo_pixmap(size: int = 56) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor("transparent"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(_ACCENT_DARK), 3))
    painter.setBrush(QColor(_ACCENT))
    painter.drawRoundedRect(3, 3, size - 6, size - 6, 14, 14)
    painter.setFont(QFont("Segoe UI", int(size * 0.45), QFont.Weight.Bold))
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "N")
    painter.end()
    return pixmap


def _brand_header(text: str, subtitle: str) -> QWidget:
    """NightWatch brand block used at the top of wizard pages."""
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    logo = QLabel()
    logo.setPixmap(_logo_pixmap())
    layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
    text_col = QVBoxLayout()
    text_col.setSpacing(2)
    title = QLabel(text)
    title.setObjectName("welcomeTitle")
    sub = QLabel(subtitle)
    sub.setObjectName("welcomeSub")
    text_col.addWidget(title)
    text_col.addWidget(sub)
    layout.addLayout(text_col)
    layout.addStretch(1)
    return widget


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler()],
    )


def _device_code() -> str:
    """Stable per-PC code (mirrors app/license.get_device_id)."""
    parts = []
    try:
        parts.append(str(uuid.getnode()))
    except Exception:
        pass
    parts.append(platform.node())
    parts.append(os.environ.get("COMPUTERNAME", ""))
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()[:8]


def _legal_dir() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        exe_dir = Path(sys.executable).resolve().parent
        candidates = [Path(meipass) if meipass else exe_dir, exe_dir / "_internal"]
        for candidate in candidates:
            for sub in (candidate, candidate / "legal"):
                if (sub / "EULA.txt").exists():
                    return sub
    return Path(__file__).resolve().parents[1] / "packaging" / "legal"


def _default_app_source() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates = [exe_dir / PROGRAM_FOLDER, exe_dir.parent / PROGRAM_FOLDER]
    else:
        candidates = [Path(__file__).resolve().parents[1] / "dist" / PROGRAM_FOLDER]
    for candidate in candidates:
        if (candidate / APP_EXE).exists():
            return candidate
    return candidates[0] if candidates else Path()


def _powershell_create_shortcut(lnk_path: Path, target: Path, arguments: str = "", workdir: str = "") -> None:
    ps = (
        "$ws = New-Object -ComObject WScript.Shell;"
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}');"
        f"$s.TargetPath = '{str(target).replace(chr(39), chr(39)*2)}';"
        f"$s.Arguments = '{arguments.replace(chr(39), chr(39)*2)}';"
        f"$s.WorkingDirectory = '{workdir.replace(chr(39), chr(39)*2)}';"
        "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=False,
        timeout=60,
    )


def _write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _running_pids(exe_name: str = APP_EXE) -> list:
    """PIDs of running NightWatch processes (empty list if none/unknown)."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for line in out.splitlines():
        parts = [p.strip('" ') for p in line.split('","')]
        if len(parts) > 1 and parts[1].isdigit():
            pids.append(int(parts[1]))
    return pids


def stop_running_app(exe_name: str = APP_EXE) -> int:
    """Closes any running NightWatch so its files can be replaced.

    Returns the number of processes that were asked to close. This is the fix
    for the install failure users hit: installing (or reinstalling) while the
    app is open locks its .exe and _internal files, and every file copy then
    dies with PermissionError [WinError 32].
    """
    pids = _running_pids(exe_name)
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                       capture_output=True, timeout=30, check=False)
    if pids:
        # Give Windows a moment to release the file handles.
        for _ in range(20):
            if not _running_pids(exe_name):
                break
            time.sleep(0.5)
    return len(pids)


class InstallWorker(QThread):
    """Copies the app folder and performs post-install steps off the GUI thread."""

    progress_changed = pyqtSignal(int, str)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, source: Path, dest: Path, desktop: bool, startmenu: bool, autostart: bool) -> None:
        super().__init__()
        self._source = Path(source)
        self._dest = Path(dest)
        self._desktop = desktop
        self._startmenu = startmenu
        self._autostart = autostart

    def run(self) -> None:
        try:
            self._install()
        except Exception as error:  # noqa: BLE001
            logger.exception("Installation failed")
            self.failed.emit(str(error))
            return
        self.finished_ok.emit()

    def _install(self) -> None:
        logger.info("Installing %s from %s to %s", APP_NAME, self._source, self._dest)

        if not (self._source / APP_EXE).exists():
            raise RuntimeError(
                f"The application folder is missing {APP_EXE}.\n\n"
                f"Folder: {self._source}\n\n"
                "Keep the NightWatch folder next to NightWatchSetup, or point "
                "the wizard at the folder that contains NightWatch.exe."
            )
        if self._source.resolve() == self._dest.resolve():
            raise RuntimeError(
                "The installation folder and the application folder are the "
                "same. Choose a different destination."
            )

        # A running app locks its own files; copying over them fails with
        # PermissionError [WinError 32]. Close it first instead of dying with
        # an opaque error about some random file deep inside _internal.
        closed = stop_running_app()
        if closed:
            self.progress_changed.emit(0, f"Closing NightWatch ({closed} process)...")
            logger.info("Closed %d running NightWatch process(es)", closed)

        self.progress_changed.emit(0, "Removing previous installation...")
        if self._dest.exists():
            try:
                shutil.rmtree(self._dest)
            except OSError as error:
                raise RuntimeError(
                    f"Could not remove the previous installation at {self._dest}.\n\n"
                    f"{type(error).__name__}: {error}\n\n"
                    "Close NightWatch (check the system tray) and make sure no "
                    "antivirus scan is holding the folder, then run setup again."
                ) from error
        self._dest.mkdir(parents=True, exist_ok=True)

        total = self._total_bytes(self._source)
        copied = 0
        last_pct = -1
        self.progress_changed.emit(0, "Copying application files...")
        for src, dst in self._iter_files():
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src, dst)
            except OSError as error:
                raise RuntimeError(
                    f"Could not copy {src.name}.\n\n"
                    f"From: {src}\nTo:   {dst}\n\n"
                    f"{type(error).__name__}: {error}\n\n"
                    "This is almost always a locked file: close NightWatch "
                    "(including the system tray icon) and run setup again."
                ) from error
            copied += src.stat().st_size
            pct = int(copied * 100 // total) if total else 0
            if pct != last_pct:
                last_pct = pct
                self.progress_changed.emit(pct, f"Copying application files... ({pct}%)")

        self.progress_changed.emit(100, "Recording accepted agreements...")
        self._write_acceptance_record()

        self.progress_changed.emit(100, "Creating shortcuts...")
        self._create_shortcuts()
        self._write_uninstaller()

        if self._autostart:
            self.progress_changed.emit(100, "Enabling autostart...")
            self._enable_autostart()

        self.progress_changed.emit(100, "Finishing...")
        logger.info("Installation completed")

    def _total_bytes(self, folder: Path) -> int:
        total = 0
        for root, _dirs, files in os.walk(folder):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return max(total, 1)

    def _iter_files(self):
        for root, _dirs, files in os.walk(self._source):
            for name in files:
                src = Path(root) / name
                rel = src.relative_to(self._source)
                yield src, self._dest / rel

    def _write_acceptance_record(self) -> None:
        content = (
            f"{APP_NAME} Installation Agreement Record\n"
            "=========================================\n"
            f"Installed on  : {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Device code   : {_device_code()}\n"
            f"Install path  : {self._dest}\n"
            "Agreements accepted:\n"
            "  - End User License Agreement (EULA)\n"
            "  - Privacy Policy\n"
            "  - Bond / Undertaking of the User\n"
            "This record is stored locally on this computer only.\n"
        )
        _write_file(self._dest / "data" / "agreement_accepted.txt", content)

    def _create_shortcuts(self) -> None:
        app_exe = self._dest / APP_EXE
        if self._desktop:
            desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
            if desktop.exists():
                _powershell_create_shortcut(desktop / f"{APP_NAME}.lnk", app_exe, workdir=str(self._dest))
        if self._startmenu:
            menu = (
                Path(os.environ.get("APPDATA", ""))
                / "Microsoft" / "Windows" / "Start Menu" / "Programs" / PROGRAM_FOLDER
            )
            menu.mkdir(parents=True, exist_ok=True)
            _powershell_create_shortcut(menu / f"{APP_NAME}.lnk", app_exe, workdir=str(self._dest))
            _powershell_create_shortcut(
                menu / "Uninstall NightWatch.lnk",
                self._dest / "uninstall.bat",
                workdir=str(self._dest),
            )

    def _enable_autostart(self) -> None:
        startup = (
            Path(os.environ.get("APPDATA", ""))
            / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        )
        command = f'start "" "{self._dest / APP_EXE}" --autostart\n'
        _write_file(startup / f"{APP_NAME}.cmd", command)

    def _write_uninstaller(self) -> None:
        content = (
            "@echo off\r\n"
            "REM NightWatch uninstaller\r\n"
            'taskkill /f /im NightWatch.exe >nul 2>&1\r\n'
            f'del /f /q "%USERPROFILE%\\Desktop\\{APP_NAME}.lnk" >nul 2>&1\r\n'
            f'del /f /q "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\{APP_NAME}.cmd" >nul 2>&1\r\n'
            f'rmdir /s /q "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\{PROGRAM_FOLDER}" >nul 2>&1\r\n'
            'echo Removing installation folder...\r\n'
            'start "" /b cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q "%~dp0""\r\n'
            "exit\r\n"
        )
        _write_file(self._dest / "uninstall.bat", content)


class _AgreementPage(QWizardPage):
    """Scrollable agreement text + mandatory "I accept" checkbox."""

    def __init__(self, title: str, filename: str, field_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setTitle(title)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(_brand_header(title, "Please read and accept to continue"))
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(_read_legal(filename))
        layout.addWidget(text, stretch=1)
        self._accept = QCheckBox("I have read and accept this agreement.")
        self._accept.setChecked(False)
        layout.addWidget(self._accept)
        self.registerField(f"{field_name}*", self._accept)


class WelcomePage(QWizardPage):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTitle("Welcome")
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(_brand_header("NightWatch", "AI CCTV Monitor — Setup"))
        layout.addSpacing(6)

        intro = QLabel(
            "This wizard installs NightWatch, an AI CCTV monitoring app for "
            "Windows 10/11 (64-bit). It watches your shop's cameras and sends a "
            "WhatsApp alert when a person enters your marked territory at night."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)
        notice = QLabel(
            "IMPORTANT NOTICES\n"
            "  - NightWatch is an aid, NOT a guarantee of security. If the camera "
            "or the software fails to detect an intrusion, it is NOT the "
            "company's fault, and the company is not responsible for any loss.\n"
            "  - FOR TESTING PURPOSES, data related to your installation (device "
            "code, event records, snapshots) may be taken / collected."
        )
        notice.setWordWrap(True)
        notice.setStyleSheet("color: #FBBF24;")
        card_layout.addWidget(notice)
        layout.addWidget(card)

        layout.addWidget(
            QLabel(
                "You must read and accept the End User License Agreement, the "
                "Privacy Policy, and the Bond / Undertaking on the next three "
                "pages before installation can begin."
            )
        )
        layout.addStretch(1)


class OptionsPage(QWizardPage):
    """Choose the install folder. The source folder is auto-detected and only
    shown for information - it is a build detail the end user should not have
    to think about, but it must be visible when auto-detection fails so the
    problem is obvious instead of mysterious.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTitle("Installation options")
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        layout.addWidget(_brand_header("Installation options", "Choose where NightWatch goes"))

        # --- readiness banner (the important bit, shown first) ----------------
        self._banner = QLabel("")
        self._banner.setWordWrap(True)
        self._banner.setMinimumHeight(44)
        self._banner.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._banner)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 14, 14, 14)
        card_layout.setSpacing(8)

        dest_label = QLabel("Install NightWatch to")
        dest_label.setObjectName("sectionLabel")
        card_layout.addWidget(dest_label)
        self._dest_edit = QLineEdit(str(_default_install_dir()))
        browse_dest = QPushButton("Browse...")
        browse_dest.clicked.connect(self._on_browse_dest)
        dest_row = QHBoxLayout()
        dest_row.addWidget(self._dest_edit, stretch=1)
        dest_row.addWidget(browse_dest)
        card_layout.addLayout(dest_row)

        self._details = QLabel("")
        self._details.setObjectName("muted")
        self._details.setWordWrap(True)
        self._details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card_layout.addWidget(self._details)

        self._source_edit = QLineEdit(str(_default_app_source()))
        self._source_edit.setVisible(False)
        # Measured once: the source never changes here, and walking ~6000 files
        # on every keystroke in the destination field would lag the page.
        self._source_size = self._folder_size(Path(self._source_edit.text().strip()))
        layout.addWidget(card)

        self._desktop_check = QCheckBox("Create a Desktop shortcut")
        self._desktop_check.setChecked(True)
        layout.addWidget(self._desktop_check)
        self._startmenu_check = QCheckBox("Create a Start Menu shortcut")
        self._startmenu_check.setChecked(True)
        layout.addWidget(self._startmenu_check)
        self._autostart_check = QCheckBox(
            "Start NightWatch automatically at logon (runs in the system tray)"
        )
        self._autostart_check.setChecked(False)
        layout.addWidget(self._autostart_check)
        layout.addStretch(1)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self._dest_edit.textChanged.connect(self.completeChanged)
        self._dest_edit.textChanged.connect(self._update_status)
        self._update_status()

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _folder_size(folder: Path) -> str:
        total = 0
        for root, _dirs, files in os.walk(folder):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return f"{total / (1024 * 1024):,.0f} MB"

    @staticmethod
    def _nearest_existing(folder: Path) -> Path:
        """The closest ancestor of `folder` that already exists."""
        current = folder
        while True:
            if current.exists():
                return current
            parent = current.parent
            if parent == current:
                return current
            current = parent

    @classmethod
    def _nearest_existing_writable(cls, folder: Path) -> bool:
        """True when the closest existing ancestor is writable.

        The destination normally does not exist yet (that is the point), so
        checking it directly would always report "no permission". Walk up until
        something real is found instead.
        """
        return os.access(str(cls._nearest_existing(folder)), os.W_OK)

    def _banner_style(self, ok: bool) -> str:
        bg = "#14532D" if ok else "#7F1D1D"
        fg = "#DCFCE7" if ok else "#FEE2E2"
        return (
            f"background-color:{bg}; color:{fg}; border-radius:8px;"
            "padding:10px 12px; font-weight:600;"
        )

    def _update_status(self) -> None:
        source = Path(self._source_edit.text().strip())
        dest_text = self._dest_edit.text().strip()
        dest = Path(dest_text) if dest_text else None

        # --- source checks --------------------------------------------------
        if not source or not (source / APP_EXE).exists():
            self._banner.setText(
                "Setup files not found. Keep the NightWatch folder next to "
                "NightWatchSetup, then run setup again."
            )
            self._banner.setStyleSheet(self._banner_style(False))
            self._details.setText("")
            self._status_label.setText("")
            return

        notes = [
            f"Ready to install {self._source_size} from {source.name}.",
        ]

        # --- destination checks ---------------------------------------------
        if dest is None:
            self._banner.setText("Choose an installation folder to continue.")
            self._banner.setStyleSheet(self._banner_style(False))
            self._details.setText("")
            self._status_label.setText("")
            return

        try:
            same = source.resolve() == dest.resolve()
        except OSError:
            same = False
        if same:
            self._banner.setText(
                "The install folder cannot be the setup folder. Pick another one."
            )
            self._banner.setStyleSheet(self._banner_style(False))
            self._details.setText("")
            self._status_label.setText("")
            return

        if dest.exists():
            notes.append(f"This will replace the existing install in {dest}.")
        if not self._nearest_existing_writable(dest):
            anchor = self._nearest_existing(dest)
            self._banner.setText(
                f"No permission to write to {anchor}. Choose another folder "
                "or run setup as Administrator."
            )
            self._banner.setStyleSheet(self._banner_style(False))
            self._details.setText("\n".join(notes))
            self._status_label.setText("")
            return

        # --- is the app already running? (it would lock its own files) -------
        running = _running_pids()
        if running:
            notes.append(
                f"NightWatch is currently running ({len(running)} process). "
                "Setup will close it automatically."
            )
            self._banner.setStyleSheet(self._banner_style(False))
            self._banner.setText("NightWatch is open - setup will close it and continue.")
        else:
            self._banner.setStyleSheet(self._banner_style(True))
            self._banner.setText("Ready to install.")

        self._details.setText("\n".join(notes))
        self._status_label.setText("")

    def isComplete(self) -> bool:
        source = Path(self._source_edit.text().strip())
        dest = self._dest_edit.text().strip()
        # Both fields must be valid: the exe check is enforced here as well as
        # shown as a banner, so Next cannot be clicked into a guaranteed failure.
        if not dest or not source or not (source / APP_EXE).exists():
            return False
        try:
            return source.resolve() != Path(dest).resolve()
        except OSError:
            return False

    def _on_browse_dest(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select the installation folder")
        if folder:
            self._dest_edit.setText(str(Path(folder) / PROGRAM_FOLDER))


class InstallPage(QWizardPage):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTitle("Installing NightWatch")
        self._done = False
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(_brand_header("Installing NightWatch", "Copying files — this can take a minute"))
        self._status = QLabel("Ready to install.")
        self._status.setObjectName("muted")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        self._progress = QProgressBar()
        self._progress.setTextVisible(True)
        layout.addWidget(self._progress)
        layout.addStretch(1)
        self._worker: InstallWorker = None

    def initializePage(self) -> None:
        wizard = self.wizard()
        source = Path(wizard.field("source"))
        dest = Path(wizard.field("dest"))
        desktop = bool(wizard.field("desktop"))
        startmenu = bool(wizard.field("startmenu"))
        autostart = bool(wizard.field("autostart"))

        wizard._install_ok = False
        self._done = False
        self._progress.setValue(0)
        self._status.setText("Copying files...")
        wizard.button(QWizard.WizardButton.CancelButton).setEnabled(False)
        wizard.button(QWizard.WizardButton.BackButton).setEnabled(False)

        self._worker = InstallWorker(source, dest, desktop, startmenu, autostart)
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished_ok)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, pct: int, status: str) -> None:
        self._progress.setValue(pct)
        self._status.setText(status)

    def _on_finished_ok(self) -> None:
        self.wizard()._install_ok = True
        self._status.setText("Installation completed.")
        self._progress.setValue(100)
        self._done = True
        self._restore_buttons()
        self.completeChanged.emit()

    def _on_failed(self, message: str) -> None:
        self._status.setText(f"Installation failed: {message}")
        self._done = True
        self._restore_buttons()
        QMessageBox.critical(self, "Installation failed", message)
        self.completeChanged.emit()

    def _restore_buttons(self) -> None:
        wizard = self.wizard()
        wizard.button(QWizard.WizardButton.CancelButton).setEnabled(True)
        wizard.button(QWizard.WizardButton.BackButton).setEnabled(True)

    def isComplete(self) -> bool:
        return self._done

    def cleanupPage(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(5000)


class FinishPage(QWizardPage):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTitle("Installation complete")
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(_brand_header("Installation complete", "NightWatch is ready"))
        self._summary = QLabel("")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        self._launch = QCheckBox("Launch NightWatch now")
        self._launch.setChecked(True)
        layout.addWidget(self._launch)
        layout.addStretch(1)
        self.registerField("launch", self._launch)

    def initializePage(self) -> None:
        if self.wizard()._install_ok:
            self._summary.setText(
                "NightWatch has been installed successfully.\n\n"
                "The agreements you accepted were recorded on this computer "
                "(see data\\agreement_accepted.txt in the installation folder).\n"
                "After launching, open Settings → License, click 'Copy Device "
                "Code', and send it to your vendor with your payment to receive "
                "a license key."
            )
        else:
            self._summary.setText(
                "Installation did not complete successfully. Please review the "
                "error message, fix the issue, and run the setup again."
            )
            self._launch.setChecked(False)


class SetupWizard(QWizard):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("NightWatch Setup")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(760, 640)
        self._install_ok = False

        self.setPage(0, WelcomePage())
        self.setPage(1, _AgreementPage("End User License Agreement", "EULA.txt", "eula_accepted"))
        self.setPage(2, _AgreementPage("Privacy Policy", "PrivacyPolicy.txt", "privacy_accepted"))
        self.setPage(3, _AgreementPage("Bond / Undertaking of the User", "Bond.txt", "bond_accepted"))

        options = OptionsPage()
        options.registerField("source", options._source_edit)
        options.registerField("dest", options._dest_edit)
        options.registerField("desktop", options._desktop_check)
        options.registerField("startmenu", options._startmenu_check)
        options.registerField("autostart", options._autostart_check)
        self.setPage(4, options)
        self.setPage(5, InstallPage())
        self.setPage(6, FinishPage())


def _read_legal(filename: str) -> str:
    try:
        return (_legal_dir() / filename).read_text(encoding="utf-8")
    except OSError as error:
        return f"(Could not load {filename}: {error})"


def _default_install_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        return Path(local) / "Programs" / PROGRAM_FOLDER
    return Path.home() / PROGRAM_FOLDER


def main() -> int:
    _setup_logging()
    logger.info("Setup started (device code %s)", _device_code())
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("NightWatch Setup")
    qapp.setStyleSheet(THEME_QSS)
    wizard = SetupWizard()
    wizard.show()
    code = qapp.exec()

    if code == 0 and getattr(wizard, "_install_ok", False) and wizard.field("launch"):
        dest = Path(wizard.field("dest"))
        try:
            subprocess.Popen([str(dest / APP_EXE)], cwd=str(dest))
        except OSError as error:
            logger.exception("Could not launch installed app")
            QMessageBox.warning(None, "Launch failed", f"Could not launch NightWatch: {error}")
    logger.info("Setup finished")
    return code


if __name__ == "__main__":
    sys.exit(main())
