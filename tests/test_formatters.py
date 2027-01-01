"""Biçimlendirme yardımcıları için birim testler."""

from __future__ import annotations

import unittest

from upm.utils.formatters import (
    format_developer,
    format_size,
    format_version,
    parse_desktop_exec,
    sanitize_app_name,
)


class TestFormatters(unittest.TestCase):
    def test_format_size_units(self) -> None:
        self.assertEqual(format_size(None), "Bilinmiyor")
        self.assertEqual(format_size(-10), "Bilinmiyor")
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(2048), "2.0 KB")
        self.assertEqual(format_size(5 * 1024 * 1024), "5.0 MB")
        self.assertEqual(format_size(2 * 1024**3), "2.00 GB")

    def test_format_version_and_developer(self) -> None:
        self.assertEqual(format_version(None), "Bilinmiyor")
        self.assertEqual(format_version("  "), "Bilinmiyor")
        self.assertEqual(format_version(" 1.2.3 "), "1.2.3")
        self.assertEqual(format_developer(""), "Bilinmiyor")
        self.assertEqual(format_developer("Mozilla Corp <dev@mozilla.org>"), "Mozilla Corp <dev@mozilla.org>")

    def test_sanitize_app_name(self) -> None:
        self.assertEqual(sanitize_app_name("code_1.90_amd64.deb"), "code_1.90")
        self.assertEqual(sanitize_app_name("MyApp-x86_64.AppImage"), "MyApp")

    def test_parse_desktop_exec(self) -> None:
        self.assertEqual(
            parse_desktop_exec('"/home/user/Applications/App.AppImage" %U'),
            ["/home/user/Applications/App.AppImage"],
        )
        self.assertEqual(
            parse_desktop_exec("firefox --new-window %u"),
            ["firefox", "--new-window"],
        )


if __name__ == "__main__":
    unittest.main()
