"""Paket ayrıştırıcıları (.deb, .flatpakref, .AppImage, .rpm, .sh/.run) için birim testler."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from upm.backends.appimage_backend import AppImageBackend, parse_appimage_filename
from upm.backends.deb_backend import (
    infer_deb_install_location,
    parse_deb_control_output,
)
from upm.backends.flatpak_backend import (
    FlatpakBackend,
    _parse_flatpak_size,
    parse_flatpakref_content,
)
from upm.backends.rpm_backend import parse_rpm_filename
from upm.backends.script_backend import ScriptBackend
from upm.models import PackageType


class TestDebParser(unittest.TestCase):
    def test_parse_deb_control_output(self) -> None:
        sample = """
 new Debian package, version 2.0.
 size 102400 bytes: control archive=1234 bytes.
 Package: örnek-uygulama
 Version: 2.4.1-1
 Architecture: amd64
 Maintainer: Açık Kaynak Ekibi <ekip@example.org>
 Installed-Size: 4096
 Description: Harika bir masaüstü uygulaması
  İkinci satır açıklaması.
"""
        fields = parse_deb_control_output(sample)
        self.assertEqual(fields["Package"], "örnek-uygulama")
        self.assertEqual(fields["Version"], "2.4.1-1")
        self.assertEqual(fields["Installed-Size"], "4096")
        self.assertEqual(fields["Maintainer"], "Açık Kaynak Ekibi <ekip@example.org>")
        self.assertIn("Harika bir masaüstü uygulaması", fields["Description"])

    def test_infer_deb_install_location(self) -> None:
        contents = (
            "drwxr-xr-x root/root 0 2025-01-01 00:00 ./opt/mytool/\n"
            "-rwxr-xr-x root/root 100 2025-01-01 00:00 ./usr/bin/mytool\n"
            "-rw-r--r-- root/root 50 2025-01-01 00:00 ./usr/share/applications/mytool.desktop\n"
        )
        loc, bins = infer_deb_install_location(contents, "mytool")
        self.assertIn("/opt/mytool", loc)
        self.assertIn("/usr/bin", loc)
        self.assertEqual(bins, ["mytool"])


class TestFlatpakParser(unittest.TestCase):
    def test_parse_flatpakref_content_and_inspect(self) -> None:
        ref_text = (
            "[Flatpak Ref]\n"
            "Title=Obsidian\n"
            "Name=md.obsidian.Obsidian\n"
            "Branch=stable\n"
            "Url=https://dl.flathub.org/repo/\n"
            "Comment=Bilgi tabanı uygulaması\n"
        )
        parsed = parse_flatpakref_content(ref_text)
        self.assertEqual(parsed["title"], "Obsidian")
        self.assertEqual(parsed["name"], "md.obsidian.Obsidian")
        self.assertEqual(parsed["branch"], "stable")

        with tempfile.TemporaryDirectory() as tmp:
            ref_file = Path(tmp) / "obsidian.flatpakref"
            ref_file.write_text(ref_text, encoding="utf-8")
            backend = FlatpakBackend()
            meta = backend.inspect_file(ref_file)
            self.assertEqual(meta.name, "Obsidian")
            self.assertEqual(meta.version, "stable")
            self.assertEqual(meta.package_type, PackageType.FLATPAK)
            self.assertEqual(meta.developer, "dl.flathub.org")
            self.assertIn("md.obsidian.Obsidian", meta.install_location)

    def test_parse_flatpak_size(self) -> None:
        self.assertEqual(_parse_flatpak_size("10 MB"), 10 * 1024**2)
        self.assertEqual(_parse_flatpak_size("1,5 GB"), int(1.5 * 1024**3))
        self.assertIsNone(_parse_flatpak_size("unknown"))


class TestAppImageBackend(unittest.TestCase):
    def test_parse_appimage_filename(self) -> None:
        name, ver = parse_appimage_filename("Obsidian-1.5.8-x86_64.AppImage")
        self.assertEqual(name, "Obsidian")
        self.assertEqual(ver, "1.5.8")

    def test_inspect_install_list_uninstall_appimage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "SampleTool-2.1.0-x86_64.AppImage"
            # Geçerli ELF başlığı simüle et
            src.write_bytes(b"\x7fELF" + b"\x00" * 2048)

            install_dir = tmp_path / "Applications"
            apps_dir = tmp_path / "applications"
            backend = AppImageBackend(install_dir=install_dir, applications_dir=apps_dir)

            meta = backend.inspect_file(src)
            self.assertEqual(meta.name, "SampleTool")
            self.assertEqual(meta.version, "2.1.0")
            self.assertEqual(meta.size_bytes, 2052)
            self.assertIsNone(meta.warning_message)

            res = backend.install_file(src)
            self.assertTrue(res.success)
            installed_file = install_dir / src.name
            self.assertTrue(installed_file.exists())
            self.assertTrue(installed_file.stat().st_mode & 0o100)

            listed = backend.list_installed()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0].name, "SampleTool")
            self.assertIsNotNone(listed[0].desktop_file)

            un_res = backend.uninstall(listed[0])
            self.assertTrue(un_res.success)
            self.assertFalse(installed_file.exists())
            self.assertFalse(Path(listed[0].desktop_file).exists())  # type: ignore[arg-type]


class TestRpmAndScriptParsers(unittest.TestCase):
    def test_parse_rpm_filename(self) -> None:
        name, ver = parse_rpm_filename("myapp-3.2.1-1.fc40.x86_64.rpm")
        self.assertEqual(name, "myapp")
        self.assertEqual(ver, "3.2.1")

    def test_script_inspect_text_and_binary(self) -> None:
        backend = ScriptBackend()
        with tempfile.TemporaryDirectory() as tmp:
            sh_file = Path(tmp) / "setup_demo.sh"
            sh_file.write_text("#!/usr/bin/env bash\necho 'Merhaba'\n", encoding="utf-8")
            meta = backend.inspect_file(sh_file)
            self.assertTrue(meta.is_script)
            self.assertIn("echo 'Merhaba'", meta.script_preview)
            self.assertIsNotNone(meta.warning_message)
            self.assertEqual(meta.extension_badge, ".sh")

            bin_run = Path(tmp) / "installer.run"
            bin_run.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 64)
            meta_bin = backend.inspect_file(bin_run)
            self.assertTrue(meta_bin.is_script)
            self.assertIn("İkili", meta_bin.script_preview)


if __name__ == "__main__":
    unittest.main()
