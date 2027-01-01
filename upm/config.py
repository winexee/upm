"""UPM kullanıcı ayarları kalıcılığı (~/.config/upm/settings.json)."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from upm.backends.custom_repo_backend import CustomRepository
from upm.backends.github_backend import parse_github_repo_url
from upm.i18n import t

VALID_LANGUAGES = ("tr", "en")
VALID_THEMES = ("system", "light", "dark")
DEFAULT_REPOS = ("deb", "flatpak", "snap")


def get_default_settings_path() -> Path:
    """Varsayılan ayar dosyasının tam yolunu döndürür."""
    return Path.home() / ".config" / "upm" / "settings.json"


@dataclass
class AppSettings:
    """Kalıcı uygulama tercihlerini temsil eder."""

    language: str = "tr"
    theme: str = "system"
    repos: dict[str, bool] = field(
        default_factory=lambda: {"deb": True, "flatpak": True, "snap": True}
    )
    github_repos: list[str] = field(default_factory=list)
    custom_repos: list[CustomRepository] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "theme": self.theme,
            "repos": {key: bool(self.repos.get(key, True)) for key in DEFAULT_REPOS},
            "github_repos": list(self.github_repos),
            "custom_repos": [repo.to_dict() for repo in self.custom_repos],
        }

    def has_custom_repo(self, repo: CustomRepository) -> bool:
        """Aynı tür ve adreste bir özel deponun zaten kayıtlı olup olmadığını kontrol eder."""
        key = repo.dedup_key
        return any(existing.dedup_key == key for existing in self.custom_repos)

    def add_custom_repo_entry(self, repo: CustomRepository) -> tuple[bool, str]:
        """Özel depoyu mükerrer değilse listeye ekler."""
        if self.has_custom_repo(repo):
            return False, t("custom_repo_err_duplicate", self.language, name=repo.name)
        self.custom_repos.append(repo)
        return True, t("custom_repo_added", self.language, name=repo.name)

    def remove_custom_repo_entry(self, repo: CustomRepository) -> bool:
        """Özel depoyu kayıtlı listeden çıkarır."""
        key = repo.dedup_key
        before = len(self.custom_repos)
        self.custom_repos = [r for r in self.custom_repos if r.dedup_key != key]
        return len(self.custom_repos) < before

    def set_custom_repo_enabled(self, repo: CustomRepository, enabled: bool) -> bool:
        """Özel deponun etkin/devre dışı durumunu günceller."""
        key = repo.dedup_key
        for existing in self.custom_repos:
            if existing.dedup_key == key:
                existing.enabled = bool(enabled)
                return True
        return False

    def add_github_repo(self, raw_url: str) -> tuple[bool, Optional[str], str]:
        """GitHub depo URL'sini doğrular ve mükerrer değilse listeye ekler.

        Returns:
            (added, owner_repo, message)
        """
        owner_repo = parse_github_repo_url(raw_url)
        if owner_repo is None:
            return False, None, "Geçersiz GitHub depo bağlantısı."

        existing_lower = {r.lower() for r in self.github_repos}
        if owner_repo.lower() in existing_lower:
            return False, owner_repo, f"{owner_repo} deposu zaten ekli."

        self.github_repos.append(owner_repo)
        return True, owner_repo, f"{owner_repo} eklendi."

    def remove_github_repo(self, owner_repo: str) -> bool:
        """Verilen GitHub deposunu listeden çıkarır."""
        target = owner_repo.lower()
        before = len(self.github_repos)
        self.github_repos = [r for r in self.github_repos if r.lower() != target]
        return len(self.github_repos) < before

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        language = str(data.get("language", "tr"))
        if language not in VALID_LANGUAGES:
            language = "tr"

        theme = str(data.get("theme", "system"))
        if theme not in VALID_THEMES:
            theme = "system"

        raw_repos = data.get("repos")
        repos: dict[str, bool] = {key: True for key in DEFAULT_REPOS}
        if isinstance(raw_repos, dict):
            for key in DEFAULT_REPOS:
                if key in raw_repos:
                    repos[key] = bool(raw_repos[key])

        github_repos: list[str] = []
        seen_gh: set[str] = set()
        raw_gh = data.get("github_repos")
        if isinstance(raw_gh, list):
            for item in raw_gh:
                if not isinstance(item, str):
                    continue
                normalized = parse_github_repo_url(item)
                if normalized is None and "/" in item and " " not in item.strip():
                    normalized = parse_github_repo_url(f"https://github.com/{item.strip()}")
                if normalized and normalized.lower() not in seen_gh:
                    seen_gh.add(normalized.lower())
                    github_repos.append(normalized)

        custom_repos: list[CustomRepository] = []
        seen_custom: set[tuple[str, str]] = set()
        raw_custom = data.get("custom_repos")
        if isinstance(raw_custom, list):
            for item in raw_custom:
                if not isinstance(item, dict):
                    continue
                parsed_repo = CustomRepository.from_dict(item)
                if parsed_repo is not None and parsed_repo.dedup_key not in seen_custom:
                    seen_custom.add(parsed_repo.dedup_key)
                    custom_repos.append(parsed_repo)

        return cls(
            language=language,
            theme=theme,
            repos=repos,
            github_repos=github_repos,
            custom_repos=custom_repos,
        )


def load_settings(path: Optional[Path] = None) -> AppSettings:
    """Ayarları JSON dosyasından okur; dosya yoksa veya bozuksa varsayılanları döndürür."""
    target = path or get_default_settings_path()
    if not target.is_file():
        return AppSettings()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return AppSettings.from_dict(raw)
    except (OSError, ValueError, TypeError):
        pass
    return AppSettings()


def save_settings(settings: AppSettings, path: Optional[Path] = None) -> Path:
    """Ayarları aynı dizinde geçici dosya + os.replace ile atomik olarak kaydeder."""
    target = path or get_default_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(settings.to_dict(), indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=".settings-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def apply_theme(theme: str) -> None:
    """Tema tercihini Libadwaita StyleManager üzerinden anında uygular."""
    try:
        import gi

        gi.require_version("Adw", "1")
        from gi.repository import Adw

        style_manager = Adw.StyleManager.get_default()
        if theme == "light":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif theme == "dark":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            style_manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
    except Exception:
        # Headless veya test ortamında GUI olmadan güvenli geçiş
        pass
