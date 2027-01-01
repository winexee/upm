"""Eksik sistem araçlarında (flatpak, rpm, snap, dpkg) zarif atlama testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from upm.backends import BackendManager
from upm.backends.flatpak_backend import FlatpakBackend
from upm.backends.rpm_backend import RpmBackend
from upm.backends.snap_backend import SnapBackend


class TestGracefulMissingTools(unittest.TestCase):
    def test_missing_tools_do_not_crash_listing(self) -> None:
        with patch("shutil.which", return_value=None):
            manager = BackendManager()
            apps = manager.list_all_installed()
            self.assertIsInstance(apps, list)

            self.assertFalse(FlatpakBackend().is_available())
            self.assertFalse(RpmBackend().is_available())
            self.assertFalse(SnapBackend().is_available())

    def test_rpm_inspect_without_rpm_gives_clear_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rpm_file = Path(tmp) / "demo-1.0-1.x86_64.rpm"
            rpm_file.write_bytes(b"fake-rpm-data")
            with patch("shutil.which", return_value=None):
                meta = RpmBackend().inspect_file(rpm_file)
                self.assertEqual(meta.name, "demo")
                self.assertFalse(meta.can_install)
                self.assertIsNotNone(meta.warning_message)
                self.assertIn("alien", meta.warning_message.lower())

    def test_unsupported_file_extension_handled_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            unknown_file = Path(tmp) / "archive.zip"
            unknown_file.write_bytes(b"PK\x03\x04")
            manager = BackendManager()
            meta = manager.inspect_file(unknown_file)
            self.assertFalse(meta.can_install)
            self.assertIsNotNone(meta.warning_message)


if __name__ == "__main__":
    unittest.main()
