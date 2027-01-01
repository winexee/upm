"""GitHub Releases adaptörü ve depo kalıcılığı için birim testler."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from upm.backends.github_backend import (
    GitHubAsset,
    compare_versions,
    fetch_latest_release,
    is_update_available,
    parse_github_repo_url,
    select_best_asset,
)
from upm.config import AppSettings, load_settings, save_settings


class TestGitHubUrlParsing(unittest.TestCase):
    def test_valid_github_urls(self) -> None:
        self.assertEqual(
            parse_github_repo_url("https://github.com/winexee/upm"),
            "winexee/upm",
        )
        self.assertEqual(
            parse_github_repo_url("https://github.com/winexee/safebox/"),
            "winexee/safebox",
        )
        self.assertEqual(
            parse_github_repo_url("https://github.com/winexee/upm.git"),
            "winexee/upm",
        )
        self.assertEqual(
            parse_github_repo_url("https://www.github.com/owner/repo-name/releases/latest"),
            "owner/repo-name",
        )
        self.assertEqual(
            parse_github_repo_url("github.com/user_1/app.linux"),
            "user_1/app.linux",
        )

    def test_invalid_and_non_github_urls_rejected(self) -> None:
        invalid_cases = [
            "",
            "   ",
            "https://gitlab.com/user/repo",
            "https://evilgithub.com/user/repo",
            "https://github.com/only-owner",
            "https://github.com/owner/repo with spaces",
            "ftp://github.com/owner/repo",
            "https://github.com/../etc",
            "not-a-url",
        ]
        for bad in invalid_cases:
            self.assertIsNone(parse_github_repo_url(bad), f"Geçersiz URL kabul edildi: {bad}")


class TestGitHubRepoDeduplication(unittest.TestCase):
    def test_duplicate_prevention_and_persistence(self) -> None:
        settings = AppSettings()
        ok1, repo1, _ = settings.add_github_repo("https://github.com/winexee/safebox/")
        self.assertTrue(ok1)
        self.assertEqual(repo1, "winexee/safebox")

        # Aynı depo farklı biçimde/büyük-küçük harfle tekrar eklenememeli
        ok2, repo2, msg2 = settings.add_github_repo("https://github.com/Winexee/SafeBox.git")
        self.assertFalse(ok2)
        self.assertEqual(repo2, "Winexee/SafeBox")
        self.assertIn("zaten ekli", msg2.lower())
        self.assertEqual(settings.github_repos, ["winexee/safebox"])

        # Atomik kaydet & yeniden yükle
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            save_settings(settings, path)
            reloaded = load_settings(path)
            self.assertEqual(reloaded.github_repos, ["winexee/safebox"])

            # Silme işlemi
            self.assertTrue(reloaded.remove_github_repo("WINEXEE/safebox"))
            self.assertEqual(reloaded.github_repos, [])


class TestVersionComparison(unittest.TestCase):
    def test_compare_versions_and_update_check(self) -> None:
        self.assertEqual(compare_versions("1.2.3", "v1.2.10"), -1)
        self.assertEqual(compare_versions("v2.0.0", "2.0.0"), 0)
        self.assertEqual(compare_versions("2.1.0", "2.0.9"), 1)
        self.assertEqual(compare_versions("1.0.0-beta.1", "1.0.0"), -1)

        self.assertTrue(is_update_available("1.0.0", "v1.1.0"))
        self.assertFalse(is_update_available("1.1.0", "v1.1.0"))
        self.assertFalse(is_update_available("2.0.0", "v1.9.9"))


class TestAssetSelection(unittest.TestCase):
    def test_selects_matching_arch_and_preferred_format(self) -> None:
        assets = [
            GitHubAsset("app-1.0-arm64.deb", "https://example/arm64.deb", 100, ".deb"),
            GitHubAsset("app-1.0-amd64.deb", "https://example/amd64.deb", 100, ".deb"),
            GitHubAsset("app-1.0-x86_64.AppImage", "https://example/x86.AppImage", 200, ".appimage"),
            GitHubAsset("app-1.0-x86_64.rpm", "https://example/x86.rpm", 120, ".rpm"),
        ]
        chosen_deb = select_best_asset(
            assets, arch="x86_64", preferred_exts=(".deb", ".appimage", ".rpm")
        )
        self.assertIsNotNone(chosen_deb)
        self.assertEqual(chosen_deb.name, "app-1.0-amd64.deb")  # type: ignore[union-attr]

        chosen_arm = select_best_asset(
            assets, arch="aarch64", preferred_exts=(".deb", ".appimage", ".rpm")
        )
        self.assertIsNotNone(chosen_arm)
        self.assertEqual(chosen_arm.name, "app-1.0-arm64.deb")  # type: ignore[union-attr]

        chosen_rpm = select_best_asset(
            assets, arch="x86_64", preferred_exts=(".rpm", ".appimage", ".deb")
        )
        self.assertIsNotNone(chosen_rpm)
        self.assertEqual(chosen_rpm.name, "app-1.0-x86_64.rpm")  # type: ignore[union-attr]


class TestFetchLatestRelease(unittest.TestCase):
    def test_fetch_success_filters_supported_assets(self) -> None:
        payload = {
            "tag_name": "v1.4.0",
            "name": "Release 1.4.0",
            "html_url": "https://github.com/winexee/upm/releases/tag/v1.4.0",
            "assets": [
                {
                    "name": "upm_1.4.0_amd64.deb",
                    "browser_download_url": "https://github.com/winexee/upm/releases/download/v1.4.0/upm_1.4.0_amd64.deb",
                    "size": 123456,
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://github.com/winexee/upm/releases/download/v1.4.0/SHA256SUMS.txt",
                    "size": 512,
                },
            ],
        }
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(payload).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp):
            result = fetch_latest_release("https://github.com/winexee/upm")
            self.assertTrue(result.success)
            self.assertEqual(result.tag_name, "v1.4.0")
            self.assertEqual(len(result.assets), 1)
            self.assertEqual(result.assets[0].name, "upm_1.4.0_amd64.deb")

    def test_fetch_handles_404_rate_limit_and_network_errors(self) -> None:
        err_404 = urllib.error.HTTPError(
            "https://api.github.com/repos/a/b/releases/latest",
            404,
            "Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b""),
        )
        with patch("urllib.request.urlopen", side_effect=err_404):
            res = fetch_latest_release("a/b")
            self.assertFalse(res.success)
            self.assertIn("404", res.message)

        err_rate = urllib.error.HTTPError(
            "https://api.github.com/repos/a/b/releases/latest",
            403,
            "Forbidden",
            hdrs={"X-RateLimit-Remaining": "0"},  # type: ignore[arg-type]
            fp=io.BytesIO(b""),
        )
        with patch("urllib.request.urlopen", side_effect=err_rate):
            res = fetch_latest_release("a/b")
            self.assertFalse(res.success)
            self.assertIn("rate limit", res.message.lower())

        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            res = fetch_latest_release("a/b")
            self.assertFalse(res.success)
            self.assertIn("ağ hatası", res.message.lower())


if __name__ == "__main__":
    unittest.main()
