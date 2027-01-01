"""Ayar kalıcılığı (upm/config.py) için birim testler."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from upm.config import AppSettings, load_settings, save_settings


class TestConfigPersistence(unittest.TestCase):
    def test_defaults_when_file_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "upm" / "settings.json"
            settings = load_settings(missing)
            self.assertEqual(settings.language, "tr")
            self.assertEqual(settings.theme, "system")
            self.assertEqual(
                settings.repos,
                {"deb": True, "flatpak": True, "snap": True},
            )

    def test_atomic_save_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "settings.json"
            original = AppSettings(
                language="en",
                theme="dark",
                repos={"deb": True, "flatpak": False, "snap": False},
            )
            saved_path = save_settings(original, target)
            self.assertEqual(saved_path, target)
            self.assertTrue(target.is_file())

            # Geçici dosya kalmadığından emin ol
            leftover_tmps = list(target.parent.glob(".settings-*.tmp"))
            self.assertEqual(leftover_tmps, [])

            reloaded = load_settings(target)
            self.assertEqual(reloaded.language, "en")
            self.assertEqual(reloaded.theme, "dark")
            self.assertEqual(
                reloaded.repos,
                {"deb": True, "flatpak": False, "snap": False},
            )

    def test_corrupted_json_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text("{invalid json!!!", encoding="utf-8")
            settings = load_settings(target)
            self.assertEqual(settings.language, "tr")
            self.assertEqual(settings.theme, "system")

    def test_invalid_values_and_partial_data_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text(
                json.dumps(
                    {
                        "language": "fr",
                        "theme": "neon",
                        "repos": {"flatpak": False},
                    }
                ),
                encoding="utf-8",
            )
            settings = load_settings(target)
            self.assertEqual(settings.language, "tr")
            self.assertEqual(settings.theme, "system")
            self.assertEqual(
                settings.repos,
                {"deb": True, "flatpak": False, "snap": True},
            )


if __name__ == "__main__":
    unittest.main()
