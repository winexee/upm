"""UPM çekirdek veri modelleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class PackageType(str, Enum):
    """Desteklenen paket ve kaynak türleri."""

    DEB = "DEB"
    FLATPAK = "Flatpak"
    APPIMAGE = "AppImage"
    RPM = "RPM"
    SNAP = "Snap"
    SCRIPT = "Betik"
    UNKNOWN = "Bilinmiyor"

    @property
    def badge_css_class(self) -> str:
        mapping = {
            PackageType.DEB: "badge-deb",
            PackageType.FLATPAK: "badge-flatpak",
            PackageType.APPIMAGE: "badge-appimage",
            PackageType.RPM: "badge-rpm",
            PackageType.SNAP: "badge-snap",
            PackageType.SCRIPT: "badge-script",
        }
        return mapping.get(self, "badge-other")

    @property
    def filter_group(self) -> str:
        if self in (PackageType.DEB, PackageType.FLATPAK, PackageType.APPIMAGE):
            return self.value
        return "Diğer"


@dataclass
class InstalledApp:
    """Sistemde kurulu bir uygulamayı temsil eder."""

    app_id: str  # Paket adı, Flatpak App ID, AppImage dosya yolu vb.
    name: str
    version: str
    package_type: PackageType
    size_bytes: Optional[int] = None
    description: str = ""
    binary_names: list[str] = field(default_factory=list)
    install_path: Optional[str] = None
    desktop_file: Optional[str] = None
    extra_identifiers: list[str] = field(default_factory=list)

    @property
    def unique_key(self) -> str:
        return f"{self.package_type.value}:{self.app_id}"


@dataclass
class PackageMetadata:
    """Kurulum dosyası (.deb, .AppImage, .flatpakref, .rpm, .run, .sh) üst verileri."""

    file_path: Path
    package_type: PackageType
    name: str
    version: str
    size_bytes: Optional[int]
    developer: str
    install_location: str
    description: str = ""
    package_id: str = ""
    launch_command: Optional[list[str]] = None
    desktop_id: Optional[str] = None
    is_script: bool = False
    script_preview: str = ""
    warning_message: Optional[str] = None
    can_install: bool = True
    extension_badge: str = ""


@dataclass
class OperationResult:
    """Kurulum, kaldırma veya temizleme işleminin sonucu."""

    target_name: str
    success: bool
    message: str
    logs: str = ""
    app: Optional[InstalledApp] = None
    launch_command: Optional[list[str]] = None


@dataclass
class LeftoverItem:
    """Gelişmiş Tarama ile bulunan artık dosya veya klasör."""

    path: Path
    item_type: str  # "Klasör", "Dosya", ".desktop Kısayolu"
    size_bytes: int
    requires_root: bool
    matched_app: str
    selected: bool = True
