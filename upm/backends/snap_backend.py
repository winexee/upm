"""Snap paket adaptörü (isteğe bağlı — sistemde snap kuruluysa etkinleşir)."""

from __future__ import annotations

from typing import Optional

from upm.backends.base import BaseBackend
from upm.models import InstalledApp, OperationResult, PackageType
from upm.utils.formatters import format_version
from upm.utils.privilege import (
    LogCallback,
    has_command,
    run_command_capture,
    run_command_streaming,
)

# Temel sistem/çalışma zamanı snap paketlerini kullanıcı uygulama listesinden ayır
_SYSTEM_SNAP_PREFIXES = (
    "core",
    "bare",
    "snapd",
    "gtk-common-themes",
    "gnome-",
    "mesa-",
    "kde-frameworks-",
    "qt5-",
)


class SnapBackend(BaseBackend):
    """Snap uygulamalarını listeleme ve kaldırma adaptörü."""

    package_type = PackageType.SNAP
    supported_extensions = ()

    def is_available(self) -> bool:
        return has_command("snap")

    def list_installed(self) -> list[InstalledApp]:
        if not self.is_available():
            return []

        proc = run_command_capture(["snap", "list"], timeout=15)
        if proc.returncode != 0:
            return []

        apps: list[InstalledApp] = []
        lines = proc.stdout.splitlines()
        for line in lines[1:]:  # İlk satır başlık (Name Version Rev Tracking Publisher Notes)
            parts = line.split()
            if len(parts) < 2:
                continue
            name = parts[0].strip()
            version = format_version(parts[1])
            notes = parts[5] if len(parts) >= 6 else ""
            if "base" in notes or "snapd" in notes:
                continue
            if name.startswith(_SYSTEM_SNAP_PREFIXES):
                continue

            apps.append(
                InstalledApp(
                    app_id=name,
                    name=name,
                    version=version,
                    package_type=PackageType.SNAP,
                    size_bytes=None,
                    install_path=f"/snap/{name}",
                    binary_names=[name],
                    extra_identifiers=[name],
                )
            )
        return sorted(apps, key=lambda a: a.name.lower())

    def uninstall(
        self,
        app: InstalledApp,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        if not self.is_available():
            return OperationResult(
                target_name=app.name,
                success=False,
                message="Sistemde 'snap' aracı bulunamadı.",
                app=app,
            )

        if on_output:
            on_output(f"Snap uygulaması kaldırılıyor: {app.app_id}")
        rc, logs = run_command_streaming(
            ["snap", "remove", app.app_id],
            privileged=True,
            on_output=on_output,
        )
        return OperationResult(
            target_name=app.name,
            success=(rc == 0),
            message=(
                f"{app.name} başarıyla kaldırıldı."
                if rc == 0
                else f"{app.name} kaldırılamadı (çıkış kodu: {rc})."
            ),
            logs=logs,
            app=app,
        )
