"""Flatpak paket adaptörü (flatpak CLI ve .flatpakref ayrıştırıcı)."""

from __future__ import annotations

import configparser
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from upm.backends.base import BaseBackend
from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import format_developer, format_version, sanitize_app_name
from upm.utils.privilege import (
    LogCallback,
    has_command,
    run_command_capture,
    run_command_streaming,
)


def parse_flatpakref_content(content: str) -> dict[str, str]:
    """Bir `.flatpakref` (INI) içeriğini ayrıştırır."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(content)
    if not parser.has_section("Flatpak Ref"):
        return {}
    return {k: v.strip() for k, v in parser["Flatpak Ref"].items()}


def _parse_flatpak_size(size_str: str) -> Optional[int]:
    """Flatpak'ın '142.3 MB' veya '512,4 kB' biçimindeki boyut dizgesini bayta çevirir."""
    if not size_str:
        return None
    cleaned = size_str.replace("\xa0", " ").replace(",", ".").strip()
    match = re.match(r"^([\d.]+)\s*([a-zA-Z]+)$", cleaned)
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    multipliers = {
        "b": 1,
        "bytes": 1,
        "kb": 1024,
        "kib": 1024,
        "mb": 1024**2,
        "mib": 1024**2,
        "gb": 1024**3,
        "gib": 1024**3,
    }
    mult = multipliers.get(unit)
    return int(value * mult) if mult else None


def _infer_developer_from_flatpak(ref_data: dict[str, str]) -> str:
    url = ref_data.get("url") or ref_data.get("homepage") or ""
    if url:
        host = urlparse(url).hostname
        if host:
            return host
    app_id = ref_data.get("name", "")
    parts = app_id.split(".")
    if len(parts) >= 2:
        return parts[1].capitalize()
    return "Bilinmiyor"


class FlatpakBackend(BaseBackend):
    """Flatpak uygulamaları ve .flatpakref dosyaları için backend."""

    package_type = PackageType.FLATPAK
    supported_extensions = (".flatpakref",)

    def is_available(self) -> bool:
        return has_command("flatpak")

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        resolved = file_path.resolve()
        ref_data: dict[str, str] = {}
        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
            ref_data = parse_flatpakref_content(content)
        except OSError:
            pass

        app_id = ref_data.get("name", "")
        title = ref_data.get("title") or app_id or sanitize_app_name(resolved.name)
        branch = format_version(ref_data.get("branch") or "stable")
        developer = format_developer(_infer_developer_from_flatpak(ref_data))
        description = ref_data.get("comment") or ref_data.get("description") or ""
        install_loc = (
            f"~/.local/share/flatpak/app/{app_id}"
            if app_id
            else "~/.local/share/flatpak/app/"
        )

        warning: Optional[str] = None
        can_install = True
        if not self.is_available():
            warning = (
                "Sistemde 'flatpak' kurulu değil. Kurulum için önce Flatpak paketini yükleyin."
            )
            can_install = False

        return PackageMetadata(
            file_path=resolved,
            package_type=PackageType.FLATPAK,
            name=title,
            version=branch,
            size_bytes=None,  # .flatpakref indirme boyutunu içermez, uzak depodan çekilir
            developer=developer,
            install_location=install_loc,
            description=description,
            package_id=app_id,
            launch_command=["flatpak", "run", app_id] if app_id else None,
            warning_message=warning,
            can_install=can_install,
            extension_badge=".flatpakref",
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        resolved = file_path.resolve()
        meta = self.inspect_file(resolved)
        if not self.is_available():
            return OperationResult(
                target_name=meta.name,
                success=False,
                message="Sistemde 'flatpak' aracı kurulu değil.",
            )

        if on_output:
            on_output(f"Flatpak uygulaması kuruluyor: {meta.name}")

        rc, logs = run_command_streaming(
            ["flatpak", "install", "--user", "-y", "--noninteractive", str(resolved)],
            privileged=False,
            on_output=on_output,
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
        if not self.is_available():
            return []

        proc = run_command_capture(
            [
                "flatpak",
                "list",
                "--app",
                "--columns=application,name,version,size,installation",
            ],
            timeout=20,
        )
        if proc.returncode != 0:
            return []

        apps: list[InstalledApp] = []
        seen: set[str] = set()
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            app_id = parts[0].strip()
            if not app_id or app_id in seen:
                continue
            seen.add(app_id)

            name = parts[1].strip() or app_id
            version = format_version(parts[2] if len(parts) > 2 else "")
            size_bytes = _parse_flatpak_size(parts[3]) if len(parts) > 3 else None
            installation = parts[4].strip() if len(parts) > 4 else "system"

            short_name = app_id.split(".")[-1].lower()
            apps.append(
                InstalledApp(
                    app_id=app_id,
                    name=name,
                    version=version,
                    package_type=PackageType.FLATPAK,
                    size_bytes=size_bytes,
                    install_path=installation,
                    binary_names=[short_name],
                    extra_identifiers=[app_id, short_name],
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
                message="Sistemde 'flatpak' aracı kurulu değil.",
                app=app,
            )

        is_user = (app.install_path or "").lower() == "user"
        cmd = ["flatpak", "uninstall", "-y", "--noninteractive"]
        if is_user:
            cmd.append("--user")
        cmd.append(app.app_id)

        if on_output:
            on_output(f"Flatpak uygulaması kaldırılıyor: {app.app_id}")

        rc, logs = run_command_streaming(
            cmd,
            privileged=not is_user,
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
