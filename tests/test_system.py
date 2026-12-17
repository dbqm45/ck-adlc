import tempfile
import unittest
from pathlib import Path

from ck import system


class NormalizeOsTest(unittest.TestCase):
    def test_families(self):
        self.assertEqual(system.normalize_os("win32"), "windows")
        self.assertEqual(system.normalize_os("cygwin"), "windows")
        self.assertEqual(system.normalize_os("darwin"), "macos")
        self.assertEqual(system.normalize_os("linux"), "linux")

    def test_detect_returns_known_family(self):
        self.assertIn(system.detect().os, {"linux", "macos", "windows"})


class WslTest(unittest.TestCase):
    def test_wsl_detected_from_proc_version(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "version"
            p.write_text("Linux version 5.15.0-microsoft-standard-WSL2", encoding="utf-8")
            self.assertTrue(system._is_wsl(p))
            p.write_text("Linux version 6.8.0-generic", encoding="utf-8")
            self.assertFalse(system._is_wsl(p))

    def test_missing_file_is_not_wsl(self):
        self.assertFalse(system._is_wsl(Path("/nonexistent/proc/version")))


if __name__ == "__main__":
    unittest.main()
