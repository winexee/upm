"""Paket backend'leri için soyut taban sınıf."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.privilege import LogCallback


class BaseBackend(ABC):
    """Her paket türü adaptörü bu arayüzü uygular."""

    package_type: PackageType = PackageType.UNKNOWN
    supported_extensions: tuple[str, ...] = ()

    def is_available(self) -> bool:
        """Gerekli sistem araçlarının kurulu olup olmadığını bildirir."""
        return True

    def supports_file(self, file_path: Path) -> bool:
        """Verilen dosya uzantısının bu backend tarafından desteklenip desteklenmediğini kontrol eder."""
        return file_path.suffix.lower() in self.supported_extensions

    def list_installed(self) -> list[InstalledApp]:
        """Bu kaynaktan kurulu uygulamaları listeler."""
        return []

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        """Kurulum dosyasından üst verileri ayrıştırır."""
        raise NotImplementedError(
            f"{self.package_type.value} için dosya inceleme desteklenmiyor."
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        """Verilen kurulum dosyasını kurar."""
        return OperationResult(
            target_name=file_path.name,
            success=False,
            message=f"{self.package_type.value} kurulumu desteklenmiyor.",
        )

    def uninstall(
        self,
        app: InstalledApp,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        """Verilen kurulu uygulamayı kaldırır."""
        return OperationResult(
            target_name=app.name,
            success=False,
            message=f"{self.package_type.value} kaldırma işlemi desteklenmiyor.",
            app=app,
        )
