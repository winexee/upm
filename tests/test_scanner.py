"""Gelişmiş Tarama motoru ve korumalı dizin güvenlik filtresi testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from upm.models import InstalledApp, LeftoverItem, PackageType
from upm.scanner import LeftoverScanner, build_app_tokens, is_safe_to_delete


class TestProtectedDirectorySafety(unittest.TestCase):
    def test_critical_system_and_user_roots_are_never_deletable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home" / "alice"
            fake_sys = Path(tmp) / "sysroot"
            fake_home.mkdir(parents=True)
            fake_sys.mkdir(parents=True)

            forbidden = [
                Path("/"),
                Path("/home"),
                Path("/usr"),
                Path("/etc"),
                Path("/var"),
                Path("/var/lib"),
                Path("/opt"),
                Path("/usr/local/share"),
                fake_home,
                fake_home / ".config",
                fake_home / ".local",
                fake_home / ".local" / "share",
                fake_home / ".local" / "share" / "applications",
                fake_home / ".cache",
                fake_home / ".local" / "state",
                fake_home / "Documents",
                fake_sys / "etc",
                fake_sys / "var" / "lib",
                fake_sys / "opt",
                fake_sys / "usr" / "local" / "share",
            ]
            for path in forbidden:
                self.assertFalse(
                    is_safe_to_delete(path, home_dir=fake_home, system_root=fake_sys),
                    f"Korumalı dizin silinebilir olarak işaretlendi: {path}",
                )

    def test_valid_app_leftover_children_are_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home" / "alice"
            fake_sys = Path(tmp) / "sysroot"
            allowed = [
                fake_home / ".config" / "obsidian",
                fake_home / ".cache" / "obsidian",
                fake_home / ".local" / "share" / "applications" / "upm-appimage-obsidian.desktop",
                fake_sys / "etc" / "obsidian",
                fake_sys / "opt" / "obsidian",
            ]
            for path in allowed:
                self.assertTrue(
                    is_safe_to_delete(path, home_dir=fake_home, system_root=fake_sys),
                    f"Geçerli artık yol reddedildi: {path}",
                )


class TestLeftoverScanner(unittest.TestCase):
    def test_build_app_tokens_filters_generic_words(self) -> None:
        app = InstalledApp(
            app_id="org.mozilla.firefox",
            name="Firefox",
            version="128.0",
            package_type=PackageType.FLATPAK,
            binary_names=["firefox", "app"],
        )
        tokens = build_app_tokens(app)
        self.assertIn("firefox", tokens)
        self.assertIn("org.mozilla.firefox", tokens)
        self.assertNotIn("app", tokens)
        self.assertNotIn("org", tokens)

    def test_scan_and_safe_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home" / "testuser"
            fake_sys = root / "sysroot"

            # Kullanıcı artıklarını oluştur
            cfg_dir = fake_home / ".config" / "myeditor"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "settings.json").write_text('{"theme":"dark"}', encoding="utf-8")

            cache_dir = fake_home / ".cache" / "myeditor-cache"
            cache_dir.mkdir(parents=True)
            (cache_dir / "blob.bin").write_bytes(b"x" * 4096)

            # İlgisiz başka bir uygulama (eşleşmemeli!)
            unrelated_dir = fake_home / ".config" / "otherapp"
            unrelated_dir.mkdir(parents=True)
            (unrelated_dir / "keep.txt").write_text("keep", encoding="utf-8")

            # Yetim .desktop dosyası
            apps_dir = fake_home / ".local" / "share" / "applications"
            apps_dir.mkdir(parents=True)
            orphan_desktop = apps_dir / "myeditor.desktop"
            orphan_desktop.write_text("[Desktop Entry]\nName=MyEditor\nExec=myeditor\n", encoding="utf-8")

            # Sistem geneli artık (/etc/myeditor)
            sys_etc = fake_sys / "etc" / "myeditor"
            sys_etc.mkdir(parents=True)
            (sys_etc / "global.conf").write_text("enabled=true", encoding="utf-8")

            removed_app = InstalledApp(
                app_id="myeditor",
                name="MyEditor",
                version="1.0.0",
                package_type=PackageType.DEB,
                binary_names=["myeditor"],
            )

            scanner = LeftoverScanner(home_dir=fake_home, system_root=fake_sys)
            leftovers = scanner.scan([removed_app])
            found_paths = {item.path for item in leftovers}

            self.assertIn(cfg_dir.resolve(), found_paths)
            self.assertIn(cache_dir.resolve(), found_paths)
            self.assertIn(orphan_desktop.resolve(), found_paths)
            self.assertIn(sys_etc.resolve(), found_paths)
            self.assertNotIn(unrelated_dir.resolve(), found_paths)

            # Sistem öğesi requires_root=True olmalı
            sys_item = next(i for i in leftovers if i.path == sys_etc.resolve())
            self.assertTrue(sys_item.requires_root)

            # Sadece kullanıcı öğelerini sil + zorla korumalı bir dizin ekle (engellenmeli)
            user_items = [i for i in leftovers if not i.requires_root]
            malicious_item = LeftoverItem(
                path=fake_home / ".config",
                item_type="Klasör",
                size_bytes=100,
                requires_root=False,
                matched_app="MyEditor",
            )
            deleted, errors, reclaimed, _logs = scanner.delete_items([*user_items, malicious_item])
            self.assertEqual(deleted, len(user_items))
            self.assertEqual(len(errors), 1)
            self.assertGreater(reclaimed, 4000)
            self.assertFalse(cfg_dir.exists())
            self.assertFalse(cache_dir.exists())
            self.assertFalse(orphan_desktop.exists())
            # Korumalı ~/.config ve ilgisiz uygulama sağlam kalmalı
            self.assertTrue((fake_home / ".config").exists())
            self.assertTrue(unrelated_dir.exists())


if __name__ == "__main__":
    unittest.main()
