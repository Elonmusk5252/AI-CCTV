import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QWizard

from installer.nightwatch_installer import (
    InstallWorker,
    OptionsPage,
    SetupWizard,
    _default_app_source,
    _device_code,
    _legal_dir,
)


class DeviceCodeTests(unittest.TestCase):
    def test_device_code_is_stable_and_short(self) -> None:
        self.assertEqual(_device_code(), _device_code())
        self.assertEqual(len(_device_code()), 8)
        self.assertTrue(_device_code().isalnum())


class PathResolutionTests(unittest.TestCase):
    def test_legal_dir_contains_agreements(self) -> None:
        legal = _legal_dir()
        self.assertTrue((legal / "EULA.txt").exists())
        self.assertTrue((legal / "PrivacyPolicy.txt").exists())
        self.assertTrue((legal / "Bond.txt").exists())

    def test_default_app_source_is_a_folder(self) -> None:
        self.assertIsInstance(_default_app_source(), Path)


class InstallWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._src = root / "app"
        self._src.mkdir()
        (self._src / "NightWatch.exe").write_bytes(b"fake exe")
        (self._src / "data").mkdir()
        (self._src / "data" / "events.db").write_bytes(b"fake db")
        self._dest = root / "installed" / "NightWatch"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_install_copies_app_and_writes_records(self) -> None:
        worker = InstallWorker(self._src, self._dest, desktop=False, startmenu=False, autostart=False)
        worker.start()
        worker.wait(60000)

        self.assertTrue((self._dest / "NightWatch.exe").exists())
        self.assertTrue((self._dest / "data" / "events.db").exists())
        self.assertTrue((self._dest / "data" / "agreement_accepted.txt").exists())
        self.assertTrue((self._dest / "uninstall.bat").exists())
        record = (self._dest / "data" / "agreement_accepted.txt").read_text(encoding="utf-8")
        self.assertIn("Bond / Undertaking", record)
        self.assertIn("Device code", record)

    def test_install_rejects_missing_app(self) -> None:
        worker = InstallWorker(Path(self._tmp.name) / "empty", self._dest, False, False, False)
        worker.start()
        worker.wait(60000)
        self.assertFalse(self._dest.exists())


class RunningAppHandlingTests(unittest.TestCase):
    """Installing while NightWatch is open locks its files and used to fail
    with an opaque PermissionError. It must now be closed first."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._src = root / "app"
        self._src.mkdir()
        (self._src / "NightWatch.exe").write_bytes(b"fake exe")
        self._dest = root / "installed" / "NightWatch"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_install_closes_running_app_before_copying(self) -> None:
        calls: list = []
        worker = InstallWorker(self._src, self._dest, False, False, False)
        with mock.patch("installer.nightwatch_installer.stop_running_app") as stop:
            stop.side_effect = lambda *a, **k: (calls.append("stop"), 1)[1]
            worker._install()
        self.assertEqual(calls, ["stop"])
        self.assertTrue((self._dest / "NightWatch.exe").exists())

    def test_locked_file_reports_a_readable_message(self) -> None:
        worker = InstallWorker(self._src, self._dest, False, False, False)
        with mock.patch("installer.nightwatch_installer.stop_running_app", return_value=0):
            with mock.patch("shutil.copy2", side_effect=PermissionError(32, "file in use")):
                with self.assertRaises(RuntimeError) as caught:
                    worker._install()
        message = str(caught.exception)
        self.assertIn("close nightwatch", message.lower())
        self.assertIn("NightWatch.exe", message)


class OptionsPageReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        self._app = QApplication.instance() or QApplication([])

    def _page(self, source, dest):
        page = OptionsPage()
        page._source_edit.setText(str(source))
        page._dest_edit.setText(str(dest))
        page._update_status()
        return page

    def test_blocks_next_when_setup_files_missing(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        page = self._page(root / "nothing-here", root / "target")
        self.assertFalse(page.isComplete())
        self.assertIn("not found", page._banner.text().lower())
        tmp.cleanup()

    def test_blocks_next_when_source_equals_destination(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        src = Path(tmp.name) / "NightWatch"
        src.mkdir()
        (src / "NightWatch.exe").write_bytes(b"x")
        page = self._page(src, src)
        self.assertFalse(page.isComplete())
        tmp.cleanup()

    def test_allows_next_on_a_valid_pair(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        src = Path(tmp.name) / "NightWatch"
        src.mkdir()
        (src / "NightWatch.exe").write_bytes(b"x")
        page = self._page(src, Path(tmp.name) / "Programs" / "NightWatch")
        self.assertTrue(page.isComplete())
        self.assertIn("Ready to install", page._banner.text())
        tmp.cleanup()


class WizardAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._src = root / "app"
        self._src.mkdir()
        (self._src / "NightWatch.exe").write_bytes(b"fake exe")
        self._dest = root / "installed"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _next_button(self, wizard: SetupWizard):
        return wizard.button(QWizard.WizardButton.NextButton)

    def test_install_is_blocked_until_agreements_accepted(self) -> None:
        wizard = SetupWizard()
        wizard.setField("source", str(self._src))
        wizard.setField("dest", str(self._dest / "NightWatch"))
        wizard.setField("desktop", False)
        wizard.setField("startmenu", False)
        wizard.setField("autostart", False)
        wizard.show()
        self._app.processEvents()

        try:
            for page_index in (1, 2, 3):
                wizard.next()
                self._app.processEvents()
                self.assertFalse(
                    self._next_button(wizard).isEnabled(),
                    f"Next on agreement page {page_index} must stay disabled until accepted",
                )
                wizard.page(page_index)._accept.setChecked(True)
                self._app.processEvents()
                self.assertTrue(
                    self._next_button(wizard).isEnabled(),
                    f"Next on agreement page {page_index} must enable after acceptance",
                )
        finally:
            wizard.close()
            self._app.processEvents()

    def test_full_wizard_installs_after_acceptance(self) -> None:
        wizard = SetupWizard()
        wizard.setField("source", str(self._src))
        wizard.setField("dest", str(self._dest / "NightWatch"))
        wizard.setField("desktop", False)
        wizard.setField("startmenu", False)
        wizard.setField("autostart", False)
        wizard.show()
        self._app.processEvents()

        try:
            for page_index in (1, 2, 3):
                wizard.page(page_index)._accept.setChecked(True)
                self._app.processEvents()
                wizard.next()
                self._app.processEvents()
            # bond (3) -> options (4) -> install (5), which starts the copy worker
            wizard.next()
            self._app.processEvents()
            wizard.next()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                self._app.processEvents()
                if getattr(wizard, "_install_ok", False):
                    break
                time.sleep(0.01)
            self.assertTrue(wizard._install_ok)
            self.assertTrue((self._dest / "NightWatch" / "NightWatch.exe").exists())
            self.assertTrue(
                (self._dest / "NightWatch" / "data" / "agreement_accepted.txt").exists()
            )
        finally:
            wizard.close()
            self._app.processEvents()


if __name__ == "__main__":
    unittest.main()
