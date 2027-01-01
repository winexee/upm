"""AppImage paket adaptörü (~/Applications entegrasyonu ve .desktop yönetimi)."""

from __future__ import annotations

import configparser
import os
import re
import shutil
import stat
from pathlib import Path
from typing import Optional

from upm.backends.base import BaseBackend
from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import format_version, sanitize_app_name
from upm.utils.privilege import LogCallback, has_command, run_command_capture


def parse_appimage_filename(filename: str) -> tuple[str, str]:
    """AppImage dosya adından uygulama adı ve sürümünü ayrıştırır.

    Örnek: 'Obsidian-1.5.8-x86_64.AppImage' -> ('Obsidian', '1.5.8')
    """
    stem = re.sub(r"\.appimage$", "", filename, flags=re.IGNORECASE)
    version_match = re.search(r"[-_vV](\d+\.\d+(?:\.\d+)*(?:[-+._a-zA-Z0-9]*)?)", stem)
    version = "Bilinmiyor"
    name = stem
    if version_match:
        version = version_match.group(1)
        # Mimari ekini sürümden ayır
        version = re.sub(
            r"[-_](x86_64|amd64|aarch64|arm64|i386|i686|linux)$",
            "",
            version,
            flags=re.IGNORECASE,
        )
        name = stem[: version_match.start()]
    clean_name = sanitize_app_name(name).replace("_", " ").replace("-", " ").strip()
    return clean_name or sanitize_app_name(filename), format_version(version)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return slug or "appimage-app"


class AppImageBackend(BaseBackend):
    """AppImage dosyaları için kurulum, .desktop entegrasyonu ve kaldırma adaptörü."""

    package_type = PackageType.APPIMAGE
    supported_extensions = (".appimage",)

    def __init__(
        self,
        install_dir: Optional[Path] = None,
        applications_dir: Optional[Path] = None,
    ) -> None:
        self.install_dir = install_dir or (Path.home() / "Applications")
        self.applications_dir = applications_dir or (
            Path.home() / ".local" / "share" / "applications"
        )
        self.local_bin_dir = Path.home() / ".local" / "bin"

    def is_available(self) -> bool:
        return True

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        resolved = file_path.resolve()
        name, version = parse_appimage_filename(resolved.name)
        size_bytes = resolved.stat().st_size if resolved.exists() else None
        dest_path = self.install_dir / resolved.name

        # Dosyanın ELF / AppImage başlığını kontrol et
        warning: Optional[str] = None
        if resolved.exists():
            try:
                with resolved.open("rb") as fh:
                    magic = fh.read(12)
                if not magic.startswith(b"\x7fELF"):
                    warning = (
                        "Bu dosya standart bir ELF/AppImage başlığına sahip görünmüyor. "
                        "Yine de çalıştırılabilir olarak kurmayı deneyebilirsiniz."
                    )
            except OSError:
                pass

        return PackageMetadata(
            file_path=resolved,
            package_type=PackageType.APPIMAGE,
            name=name,
            version=version,
            size_bytes=size_bytes,
            developer="Bilinmiyor",
            install_location=f"~/Applications/{resolved.name}",
            description="Taşınabilir AppImage uygulaması (masaüstü kısayolu oluşturulur).",
            package_id=str(dest_path),
            launch_command=[str(dest_path)],
            warning_message=warning,
            can_install=resolved.exists(),
            extension_badge=".AppImage",
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        resolved = file_path.resolve()
        meta = self.inspect_file(resolved)
        if not resolved.exists():
            return OperationResult(
                target_name=meta.name,
                success=False,
                message="AppImage dosyası bulunamadı.",
            )

        logs: list[str] = []

        def emit(msg: str) -> None:
            logs.append(msg)
            if on_output:
                on_output(msg)

        try:
            self.install_dir.mkdir(parents=True, exist_ok=True)
            self.applications_dir.mkdir(parents=True, exist_ok=True)

            dest_path = self.install_dir / resolved.name
            if resolved != dest_path:
                emit(f"Dosya kopyalanıyor: {dest_path}")
                shutil.copy2(resolved, dest_path)
            else:
                emit(f"Dosya zaten hedef dizinde: {dest_path}")

            # Çalıştırma izni ver
            current_mode = dest_path.stat().st_mode
            dest_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            emit("Çalıştırma izni verildi (chmod +x).")

            # .desktop kısayolu oluştur
            slug = _slugify(meta.name)
            desktop_path = self.applications_dir / f"upm-appimage-{slug}.desktop"
            desktop_content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={meta.name}\n"
                f"Comment={meta.name} (AppImage - UPM ile kuruldu)\n"
                f'Exec="{dest_path}" %U\n'
                "Icon=application-x-executable\n"
                "Terminal=false\n"
                "Categories=Utility;\n"
                f"X-UPM-AppImage-Path={dest_path}\n"
                f"X-UPM-Version={meta.version}\n"
            )
            desktop_path.write_text(desktop_content, encoding="utf-8")
            emit(f"Masaüstü kısayolu oluşturuldu: {desktop_path}")

            if has_command("update-desktop-database"):
                run_command_capture(
                    ["update-desktop-database", str(self.applications_dir)],
                    timeout=10,
                )

            return OperationResult(
                target_name=meta.name,
                success=True,
                message=f"{meta.name} ~/Applications klasörüne kuruldu ve uygulama menüsüne eklendi.",
                logs="\n".join(logs),
                launch_command=[str(dest_path)],
            )
        except OSError as exc:
            emit(f"Hata: {exc}")
            return OperationResult(
                target_name=meta.name,
                success=False,
                message=f"AppImage kurulumu başarısız oldu: {exc}",
                logs="\n".join(logs),
            )

    def list_installed(self) -> list[InstalledApp]:
        apps: list[InstalledApp] = []
        seen_paths: set[Path] = set()
        desktop_map = self._map_appimage_desktops()

        search_dirs = [self.install_dir, self.local_bin_dir]
        for directory in search_dirs:
            if not directory.is_dir():
                continue
            try:
                entries = list(directory.iterdir())
            except OSError:
                continue
            for entry in entries:
                if not entry.is_file():
                    continue
                if entry.suffix.lower() != ".appimage":
                    continue
                resolved = entry.resolve()
                if resolved in seen_paths:
                    continue
                seen_paths.add(resolved)

                name, version = parse_appimage_filename(entry.name)
                try:
                    size_bytes: Optional[int] = entry.stat().st_size
                except OSError:
                    size_bytes = None

                desktop_file = desktop_map.get(str(resolved)) or desktop_map.get(str(entry))
                apps.append(
                    InstalledApp(
                        app_id=str(entry),
                        name=name,
                        version=version,
                        package_type=PackageType.APPIMAGE,
                        size_bytes=size_bytes,
                        install_path=str(entry),
                        desktop_file=desktop_file,
                        binary_names=[entry.stem, _slugify(name)],
                        extra_identifiers=[name.lower(), _slugify(name)],
                    )
                )

        return sorted(apps, key=lambda a: a.name.lower())

    def _map_appimage_desktops(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        if not self.applications_dir.is_dir():
            return mapping
        for dfile in self.applications_dir.glob("*.desktop"):
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(dfile, encoding="utf-8")
            except (OSError, configparser.Error, UnicodeDecodeError):
                continue
            if not parser.has_section("Desktop Entry"):
                continue
            section = parser["Desktop Entry"]
            explicit = section.get("X-UPM-AppImage-Path", "").strip()
            if explicit:
                mapping[explicit] = str(dfile)
                continue
            exec_val = section.get("Exec", "")
            if ".appimage" in exec_val.lower():
                # Exec içindeki tırnaklı veya düz yolu çıkar
                match = re.search(r'"([^"]+\.AppImage)"|(\S+\.AppImage)', exec_val, re.IGNORECASE)
                if match:
                    found_path = match.group(1) or match.group(2)
                    if found_path:
                        mapping[found_path] = str(dfile)
        return mapping

    def uninstall(
        self,
        app: InstalledApp,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        logs: list[str] = []

        def emit(msg: str) -> None:
            logs.append(msg)
            if on_output:
                on_output(msg)

        target_path = Path(app.install_path or app.app_id)
        try:
            if target_path.exists():
                target_path.unlink()
                emit(f"AppImage dosyası silindi: {target_path}")
            else:
                emit(f"Dosya zaten mevcut değil: {target_path}")

            if app.desktop_file:
                dpath = Path(app.desktop_file)
                if dpath.exists():
                    dpath.unlink()
                    emit(f"Masaüstü kısayolu silindi: {dpath}")

            if has_command("update-desktop-database") and self.applications_dir.is_dir():
                run_command_capture(
                    ["update-desktop-database", str(self.applications_dir)],
                    timeout=10,
                )

            return OperationResult(
                target_name=app.name,
                success=True,
                message=f"{app.name} başarıyla kaldırıldı.",
                logs="\n".join(logs),
                app=app,
            )
        except OSError as exc:
            emit(f"Silme hatası: {exc}")
            return OperationResult(
                target_name=app.name,
                success=False,
                message=f"{app.name} kaldırılamadı: {exc}",
                logs="\n".join(logs),
                app=app,
            )
