"""RPM / DNF paket adaptörü (rpm/dnf varsa doğrudan, yoksa açık uyarı ve Alien bilgisi)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from upm.backends.base import BaseBackend
from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import format_developer, format_version, sanitize_app_name
from upm.utils.privilege import (
    LogCallback,
    has_command,
    run_command_capture,
    run_command_streaming,
)


def parse_rpm_filename(filename: str) -> tuple[str, str]:
    """RPM dosya adından paket adı ve sürümünü tahmin eder (rpm aracı yokken yedek)."""
    stem = re.sub(r"\.rpm$", "", filename, flags=re.IGNORECASE)
    # Tipik RPM biçimi: ad-surum-release.arch
    match = re.match(r"^(.+?)-(\d+[^-]*)-[^-]+$", stem)
    if match:
        return match.group(1), format_version(match.group(2))
    return sanitize_app_name(filename), "Bilinmiyor"


class RpmBackend(BaseBackend):
    """RPM tabanlı paketler için adaptör."""

    package_type = PackageType.RPM
    supported_extensions = (".rpm",)

    def is_available(self) -> bool:
        return has_command("rpm") or has_command("dnf")

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        resolved = file_path.resolve()
        file_size = resolved.stat().st_size if resolved.exists() else None

        if has_command("rpm"):
            fmt = "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\t%{VENDOR}\t%{SUMMARY}"
            proc = run_command_capture(
                ["rpm", "-qp", "--queryformat", fmt, str(resolved)],
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                parts = proc.stdout.strip().split("\t")
                name = parts[0] if len(parts) > 0 and parts[0] else sanitize_app_name(resolved.name)
                version = format_version(parts[1] if len(parts) > 1 else "")
                try:
                    size_bytes: Optional[int] = int(parts[2]) if len(parts) > 2 else file_size
                except ValueError:
                    size_bytes = file_size
                vendor = format_developer(
                    parts[3] if len(parts) > 3 and parts[3] != "(none)" else ""
                )
                summary = parts[4] if len(parts) > 4 else ""
                return PackageMetadata(
                    file_path=resolved,
                    package_type=PackageType.RPM,
                    name=name,
                    version=version,
                    size_bytes=size_bytes,
                    developer=vendor,
                    install_location="/usr/bin, /usr/share",
                    description=summary,
                    package_id=name,
                    launch_command=[name],
                    can_install=True,
                    extension_badge=".rpm",
                )

        # Sistemde rpm/dnf yoksa kullanıcıyı açıkça bilgilendir
        name, version = parse_rpm_filename(resolved.name)
        has_alien = has_command("alien")
        if has_alien:
            warning = (
                "Bu sistemde yerel 'rpm'/'dnf' bulunmuyor. Kurulu olan 'alien' aracı ile "
                ".rpm paketi dönüştürülerek kurulabilir."
            )
        else:
            warning = (
                "Bu sistemde 'rpm' veya 'dnf' kurulu değil (Debian/Ubuntu tabanlı sistem). "
                "RPM paketlerini kurmak için 'alien' aracını (sudo apt install alien) "
                "kurabilir veya paketin .deb / .AppImage / Flatpak sürümünü tercih edebilirsiniz."
            )

        return PackageMetadata(
            file_path=resolved,
            package_type=PackageType.RPM,
            name=name,
            version=version,
            size_bytes=file_size,
            developer="Bilinmiyor",
            install_location="/usr/bin (RPM)",
            description="RPM paketi",
            package_id=name,
            warning_message=warning,
            can_install=has_alien,
            extension_badge=".rpm",
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        resolved = file_path.resolve()
        meta = self.inspect_file(resolved)

        if has_command("dnf"):
            if on_output:
                on_output(f"DNF ile RPM kuruluyor: {resolved.name}")
            rc, logs = run_command_streaming(
                ["dnf", "install", "-y", str(resolved)],
                privileged=True,
                on_output=on_output,
            )
        elif has_command("rpm"):
            if on_output:
                on_output(f"RPM paketi kuruluyor: {resolved.name}")
            rc, logs = run_command_streaming(
                ["rpm", "-Uvh", str(resolved)],
                privileged=True,
                on_output=on_output,
            )
        elif has_command("alien"):
            if on_output:
                on_output(f"Alien ile RPM dönüştürülüp kuruluyor: {resolved.name}")
            rc, logs = run_command_streaming(
                ["alien", "-i", str(resolved)],
                privileged=True,
                on_output=on_output,
            )
        else:
            msg = (
                "Sistemde 'dnf', 'rpm' veya 'alien' bulunamadığı için .rpm paketi kurulamadı. "
                "Debian/Ubuntu üzerinde 'sudo apt install alien' ile RPM desteği ekleyebilirsiniz."
            )
            if on_output:
                on_output(msg)
            return OperationResult(
                target_name=meta.name,
                success=False,
                message=msg,
                logs=msg,
            )

        return OperationResult(
            target_name=meta.name,
            success=(rc == 0),
            message=(
                f"{meta.name} başarıyla kuruldu."
                if rc == 0
                else f"{meta.name} kurulumu başarısız oldu (çıkış kodu: {rc})."
            ),
            logs=logs,
            launch_command=meta.launch_command if rc == 0 else None,
        )

    def list_installed(self) -> list[InstalledApp]:
        # Debian tabanlı sistemlerde rpm yüklü olsa bile yerel paket yöneticisi dpkg ise çakışmayı önle
        if not has_command("rpm"):
            return []
        proc = run_command_capture(
            ["rpm", "-qa", "--queryformat", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\n"],
            timeout=20,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []

        apps: list[InstalledApp] = []
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            name = parts[0].strip()
            version = format_version(parts[1])
            try:
                size_bytes: Optional[int] = int(parts[2]) if len(parts) > 2 else None
            except ValueError:
                size_bytes = None
            apps.append(
                InstalledApp(
                    app_id=name,
                    name=name,
                    version=version,
                    package_type=PackageType.RPM,
                    size_bytes=size_bytes,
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
        if has_command("dnf"):
            cmd = ["dnf", "remove", "-y", app.app_id]
        elif has_command("rpm"):
            cmd = ["rpm", "-e", app.app_id]
        else:
            return OperationResult(
                target_name=app.name,
                success=False,
                message="Sistemde 'dnf' veya 'rpm' aracı bulunamadı.",
                app=app,
            )

        if on_output:
            on_output(f"RPM paketi kaldırılıyor: {app.app_id}")
        rc, logs = run_command_streaming(cmd, privileged=True, on_output=on_output)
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
