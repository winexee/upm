"""Tüm paket adaptörlerini birleştiren merkezi yönetici (BackendManager)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from upm.backends.appimage_backend import AppImageBackend
from upm.backends.base import BaseBackend
from upm.backends.deb_backend import DebBackend
from upm.backends.flatpak_backend import FlatpakBackend
from upm.backends.rpm_backend import RpmBackend
from upm.backends.script_backend import ScriptBackend
from upm.backends.snap_backend import SnapBackend
from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import sanitize_app_name
from upm.utils.privilege import LogCallback


class BackendManager:
    """Kurulum ve yönetim modları için tüm paket backend'lerini koordine eder."""

    def __init__(self, backends: Optional[list[BaseBackend]] = None) -> None:
        self.backends: list[BaseBackend] = backends or [
            DebBackend(),
            FlatpakBackend(),
            AppImageBackend(),
            SnapBackend(),
            RpmBackend(),
            ScriptBackend(),
        ]
        self._by_type: dict[PackageType, BaseBackend] = {
            b.package_type: b for b in self.backends
        }

    def get_backend_for_file(self, file_path: Path) -> Optional[BaseBackend]:
        """Dosya uzantısına göre uygun backend'i döndürür."""
        for backend in self.backends:
            if backend.supports_file(file_path):
                return backend
        return None

    def get_backend_for_type(self, package_type: PackageType) -> Optional[BaseBackend]:
        return self._by_type.get(package_type)

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        """Kurulum dosyasını uygun backend ile inceler."""
        resolved = file_path.resolve()
        backend = self.get_backend_for_file(resolved)
        if not backend:
            size_bytes = resolved.stat().st_size if resolved.exists() else None
            return PackageMetadata(
                file_path=resolved,
                package_type=PackageType.UNKNOWN,
                name=sanitize_app_name(resolved.name),
                version="Bilinmiyor",
                size_bytes=size_bytes,
                developer="Bilinmiyor",
                install_location="Desteklenmiyor",
                warning_message=(
                    f"'{resolved.suffix or resolved.name}' dosya türü desteklenmiyor. "
                    "Desteklenen türler: .deb, .AppImage, .flatpakref, .rpm, .run, .sh"
                ),
                can_install=False,
                extension_badge=resolved.suffix or "?",
            )
        return backend.inspect_file(resolved)

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        """Kurulum dosyasını uygun backend ile kurar."""
        resolved = file_path.resolve()
        backend = self.get_backend_for_file(resolved)
        if not backend:
            return OperationResult(
                target_name=resolved.name,
                success=False,
                message="Bu dosya türü için desteklenen bir kurulum aracı bulunamadı.",
            )
        return backend.install_file(resolved, on_output=on_output)

    def list_all_installed(
        self,
        enabled_repos: Optional[dict[str, bool]] = None,
    ) -> list[InstalledApp]:
        """Mevcut tüm backend'lerden kurulu uygulamaları güvenli biçimde toplar."""
        repo_key_map = {
            PackageType.DEB: "deb",
            PackageType.FLATPAK: "flatpak",
            PackageType.SNAP: "snap",
        }
        all_apps: list[InstalledApp] = []
        for backend in self.backends:
            if not backend.is_available():
                continue
            repo_key = repo_key_map.get(backend.package_type)
            if enabled_repos is not None and repo_key is not None:
                if not enabled_repos.get(repo_key, True):
                    continue
            try:
                all_apps.extend(backend.list_installed())
            except Exception:
                # Tek bir backend hata verse bile diğerleri çalışmaya devam eder
                continue
        all_apps.sort(key=lambda a: (a.name.lower(), a.package_type.value))
        return all_apps

    def uninstall_app(
        self,
        app: InstalledApp,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        """Verilen uygulamayı ait olduğu backend ile kaldırır."""
        backend = self.get_backend_for_type(app.package_type)
        if not backend:
            return OperationResult(
                target_name=app.name,
                success=False,
                message=f"{app.package_type.value} için kaldırma adaptörü bulunamadı.",
                app=app,
            )
        return backend.uninstall(app, on_output=on_output)


__all__ = [
    "AppImageBackend",
    "BackendManager",
    "BaseBackend",
    "DebBackend",
    "FlatpakBackend",
    "RpmBackend",
    "ScriptBackend",
    "SnapBackend",
]
