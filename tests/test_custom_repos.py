"""Manuel / özel depo (APT/PPA, Flatpak .flatpakrepo, GitHub) doğrulama, güvenlik ve kalıcılık testleri."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from upm.backends.custom_repo_backend import (
    CustomRepository,
    add_custom_repository,
    is_safe_apt_source_file,
    remove_custom_repository,
    validate_apt_deb_line,
    validate_custom_repo_input,
    validate_flatpakrepo_url,
    validate_ppa,
)
from upm.config import AppSettings, load_settings, save_settings
from upm.i18n import TRANSLATIONS, t


class TestCustomRepoValidation(unittest.TestCase):
    def test_validate_ppa(self) -> None:
        self.assertEqual(validate_ppa("ppa:mozillateam/ppa"), "ppa:mozillateam/ppa")
        self.assertEqual(validate_ppa("  ppa:graphics-drivers/ppa  "), "ppa:graphics-drivers/ppa")
        self.assertIsNone(validate_ppa("ppa:onlyuser"))
        self.assertIsNone(validate_ppa("ppa:user/repo; rm -rf /"))
        self.assertIsNone(validate_ppa("https://launchpad.net/foo"))

    def test_validate_apt_deb_line(self) -> None:
        valid_simple = "deb https://packages.example.com/apt stable main"
        self.assertEqual(validate_apt_deb_line(valid_simple), valid_simple)

        valid_opts = "deb [arch=amd64 signed-by=/usr/share/keyrings/foo.gpg] https://repo.example.org/deb jammy main contrib"
        self.assertEqual(validate_apt_deb_line(valid_opts), valid_opts)

        # Kabuk enjeksiyonu ve geçersiz şemalar reddedilmeli
        self.assertIsNone(validate_apt_deb_line("deb ftp://example.com/apt stable main"))
        self.assertIsNone(validate_apt_deb_line("deb https://example.com/apt stable main; id"))
        self.assertIsNone(validate_apt_deb_line("deb https://example.com/apt $(whoami) main"))
        self.assertIsNone(validate_apt_deb_line("deb https://example.com/apt"))
        self.assertIsNone(validate_apt_deb_line("deb [unclosed https://example.com/apt stable main"))

    def test_validate_flatpakrepo_url(self) -> None:
        valid = "https://dl.flathub.org/repo/flathub.flatpakrepo"
        self.assertEqual(validate_flatpakrepo_url(valid), valid)
        self.assertIsNone(validate_flatpakrepo_url("https://dl.flathub.org/repo/flathub.flatpakref"))
        self.assertIsNone(validate_flatpakrepo_url("ftp://dl.flathub.org/repo/flathub.flatpakrepo"))
        self.assertIsNone(validate_flatpakrepo_url("https://example.com/a.flatpakrepo;ls"))

    def test_validate_custom_repo_input_all_kinds(self) -> None:
        gh_repo, gh_err = validate_custom_repo_input(
            "github", "https://github.com/winexee/upm.git", "UPM"
        )
        self.assertIsNone(gh_err)
        self.assertIsNotNone(gh_repo)
        self.assertEqual(gh_repo.repo_type, "github")  # type: ignore[union-attr]
        self.assertEqual(gh_repo.address, "winexee/upm")  # type: ignore[union-attr]

        ppa_repo, ppa_err = validate_custom_repo_input("apt_ppa", "ppa:mozillateam/ppa")
        self.assertIsNone(ppa_err)
        self.assertEqual(ppa_repo.repo_type, "ppa")  # type: ignore[union-attr]

        apt_repo, apt_err = validate_custom_repo_input(
            "apt_ppa",
            "deb https://packages.example.com/apt noble main",
            "Example Repo",
        )
        self.assertIsNone(apt_err)
        self.assertEqual(apt_repo.repo_type, "apt")  # type: ignore[union-attr]
        self.assertTrue(is_safe_apt_source_file(apt_repo.source_file))  # type: ignore[union-attr]

        fp_repo, fp_err = validate_custom_repo_input(
            "flatpak",
            "https://dl.flathub.org/repo/flathub.flatpakrepo",
            "flathub-beta",
        )
        self.assertIsNone(fp_err)
        self.assertEqual(fp_repo.repo_type, "flatpak")  # type: ignore[union-attr]
        self.assertEqual(fp_repo.name, "flathub-beta")  # type: ignore[union-attr]

        # İngilizce hata mesajı testi
        bad_repo, bad_err = validate_custom_repo_input("flatpak", "https://example.com/bad", lang="en")
        self.assertIsNone(bad_repo)
        self.assertIn(".flatpakrepo", bad_err or "")


class TestCustomRepoPersistenceAndSafety(unittest.TestCase):
    def test_custom_repos_save_reload_dedup_and_toggle(self) -> None:
        settings = AppSettings()
        repo1 = CustomRepository(
            repo_type="ppa",
            name="Mozilla PPA",
            address="ppa:mozillateam/ppa",
            enabled=True,
        )
        repo2 = CustomRepository(
            repo_type="flatpak",
            name="flathub",
            address="https://dl.flathub.org/repo/flathub.flatpakrepo",
            enabled=True,
        )

        ok1, _ = settings.add_custom_repo_entry(repo1)
        ok_dup, _ = settings.add_custom_repo_entry(repo1)
        ok2, _ = settings.add_custom_repo_entry(repo2)
        self.assertTrue(ok1)
        self.assertFalse(ok_dup)
        self.assertTrue(ok2)

        settings.set_custom_repo_enabled(repo1, False)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            save_settings(settings, path)
            reloaded = load_settings(path)
            self.assertEqual(len(reloaded.custom_repos), 2)
            self.assertFalse(reloaded.custom_repos[0].enabled)
            self.assertEqual(reloaded.custom_repos[1].repo_type, "flatpak")

            self.assertTrue(reloaded.remove_custom_repo_entry(repo1))
            self.assertEqual(len(reloaded.custom_repos), 1)

    def test_safe_apt_source_file_check(self) -> None:
        self.assertTrue(is_safe_apt_source_file("/etc/apt/sources.list.d/upm-custom-foo.list"))
        self.assertFalse(is_safe_apt_source_file("/etc/apt/sources.list"))
        self.assertFalse(is_safe_apt_source_file("/etc/apt/sources.list.d/ubuntu.sources"))
        self.assertFalse(is_safe_apt_source_file("/etc/passwd"))

    def test_add_and_remove_mocked_pkexec_and_flatpak(self) -> None:
        ppa = CustomRepository(repo_type="ppa", name="Test PPA", address="ppa:user/test")
        cancelled = subprocess.CompletedProcess(args=[], returncode=126, stdout="", stderr="")
        with (
            patch("upm.backends.custom_repo_backend.has_command", return_value=True),
            patch("upm.backends.custom_repo_backend.run_command_capture", return_value=cancelled),
        ):
            ok, msg = add_custom_repository(ppa, lang="tr")
            self.assertFalse(ok)
            self.assertIn("pkexec", msg.lower())

        fp = CustomRepository(
            repo_type="flatpak",
            name="flathub",
            address="https://dl.flathub.org/repo/flathub.flatpakrepo",
        )
        ok_proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with (
            patch("upm.backends.custom_repo_backend.has_command", return_value=True),
            patch("upm.backends.custom_repo_backend.run_command_capture", return_value=ok_proc) as mock_run,
        ):
            ok_add, _ = add_custom_repository(fp, lang="en")
            self.assertTrue(ok_add)
            mock_run.assert_called_with(
                ["flatpak", "remote-add", "--if-not-exists", "--user", "flathub", fp.address],
                privileged=False,
                timeout=60,
            )
            ok_rm, _ = remove_custom_repository(fp, lang="en")
            self.assertTrue(ok_rm)
            mock_run.assert_called_with(
                ["flatpak", "remote-delete", "--force", "--user", "flathub"],
                privileged=False,
                timeout=30,
            )

    def test_translations_tr_and_en_keys_match(self) -> None:
        self.assertEqual(set(TRANSLATIONS["tr"].keys()), set(TRANSLATIONS["en"].keys()))
        self.assertEqual(t("custom_repo_group_title", "tr"), "Manuel Depo Ekle")
        self.assertEqual(t("custom_repo_group_title", "en"), "Add Custom Repository")


if __name__ == "__main__":
    unittest.main()
