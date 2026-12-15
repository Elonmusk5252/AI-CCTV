import tempfile
import unittest
from pathlib import Path

from app.ui.app import AUTOSTART_SCRIPT_NAME, install_autostart, uninstall_autostart


class AutostartTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._startup = Path(self._tmp.name) / "Startup"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_install_creates_script_in_startup_folder(self) -> None:
        script = install_autostart(self._startup)
        self.assertEqual(script, self._startup / AUTOSTART_SCRIPT_NAME)
        self.assertTrue(script.exists())
        content = script.read_text(encoding="ascii")
        self.assertIn("--autostart", content)

    def test_uninstall_removes_script(self) -> None:
        install_autostart(self._startup)
        self.assertTrue(uninstall_autostart(self._startup))
        self.assertFalse((self._startup / AUTOSTART_SCRIPT_NAME).exists())

    def test_uninstall_without_script_returns_false(self) -> None:
        self.assertFalse(uninstall_autostart(self._startup))


if __name__ == "__main__":
    unittest.main()
