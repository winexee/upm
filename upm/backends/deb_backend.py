"""DEB / APT paket adaptörü (dpkg-deb, dpkg-query, apt-get)."""

from __future__ import annotations

import configparser
from pathlib import Path
from typing import Optional

from upm.backends.base import BaseBackend
from upm.models import InstalledApp, OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import (
    format_developer,
    format_version,
    parse_desktop_exec,
    sanitize_app_name,
)
from upm.utils.privilege import (
    LogCallback,
    has_command,
    run_command_capture,
    run_command_streaming,
)


def parse_deb_control_output(raw_output: str) -> dict[str, str]:
    """`dpkg-deb -I` çıktısından kontrol alanlarını (Package, Version, vb.) ayrıştırır."""
    fields: dict[str, str] = {}
    current_key: Optional[str] = None
    for line in raw_output.splitlines():
        if not line.strip():
            continue
        # dpkg-deb -I satırları genelde bir boşlukla başlar: " Package: foo"
        stripped = line[1:] if line.startswith(" ") else line
        if stripped.startswith(" ") and current_key:
            # Çok satırlı alanın devamı (ör. Description)
            cont = stripped.strip()
            if cont != ".":
                fields[current_key] = f"{fields[current_key]}\n{cont}"
            continue
        if ":" in stripped:
            key, _, value = stripped.partition(":")
            key_clean = key.strip()
            if key_clean and " " not in key_clean:
                fields[key_clean] = value.strip()
                current_key = key_clean
    return fields


def infer_deb_install_location(contents_output: str, package_name: str) -> tuple[str, list[str]]:
    """`dpkg-deb -c` dosya listesinden ana kurulum dizinlerini ve ikilileri tahmin eder."""
    locations: list[str] = []
    binaries: list[str] = []
    seen_locs: set[str] = set()

    for line in contents_output.splitlines():
        parts = line.split()
        if not parts:
            continue
        raw_path = parts[-1].lstrip(".")
        if not raw_path.startswith("/"):
            raw_path = "/" + raw_path

        if raw_path.startswith("/opt/"):
            segments = raw_path.split("/")
            if len(segments) >= 3 and segments[2]:
                loc = f"/opt/{segments[2]}"
                if loc not in seen_locs:
                    seen_locs.add(loc)
                    locations.append(loc)
        elif raw_path.startswith("/usr/bin/") and len(raw_path) > len("/usr/bin/"):
            bin_name = raw_path.split("/")[-1]
            if bin_name and bin_name not in binaries:
                binaries.append(bin_name)
            if "/usr/bin" not in seen_locs:
                seen_locs.add("/usr/bin")
                locations.append("/usr/bin")
        elif raw_path.startswith("/usr/local/bin/"):
            if "/usr/local/bin" not in seen_locs:
                seen_locs.add("/usr/local/bin")
                locations.append("/usr/local/bin")
        elif raw_path.startswith("/usr/share/applications/") and raw_path.endswith(".desktop"):
            if "/usr/share/applications" not in seen_locs:
                seen_locs.add("/usr/share/applications")
                locations.append("/usr/share/applications")

    if not locations:
        return f"/usr/bin, /usr/share/{package_name}", binaries
    return ", ".join(locations[:3]), binaries


class DebBackend(BaseBackend):
    """Debian/Ubuntu .deb paketleri için backend."""

    package_type = PackageType.DEB
    supported_extensions = (".deb",)

    def is_available(self) -> bool:
        return has_command("dpkg-query") or has_command("dpkg-deb")

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        resolved = file_path.resolve()
        if not has_command("dpkg-deb"):
            return PackageMetadata(
                file_path=resolved,
                package_type=PackageType.DEB,
                name=sanitize_app_name(resolved.name),
                version="Bilinmiyor",
                size_bytes=resolved.stat().st_size if resolved.exists() else None,
                developer="Bilinmiyor",
                install_location="/usr/bin",
                warning_message="Sistemde 'dpkg-deb' aracı bulunamadı; .deb kurulumu desteklenmiyor.",
                can_install=False,
                extension_badge=".deb",
            )

        info_proc = run_command_capture(["dpkg-deb", "-I", str(resolved)], timeout=20)
        fields = parse_deb_control_output(info_proc.stdout)

        pkg_name = fields.get("Package") or sanitize_app_name(resolved.name)
        version = format_version(fields.get("Version"))
        developer = format_developer(fields.get("Maintainer"))
        description = fields.get("Description", "").splitlines()[0] if fields.get("Description") else ""

        size_bytes: Optional[int] = None
        if "Installed-Size" in fields:
            try:
                # dpkg Installed-Size KiB cinsindendir
                size_bytes = int(fields["Installed-Size"]) * 1024
            except ValueError:
                size_bytes = None
        if size_bytes is None and resolved.exists():
            size_bytes = resolved.stat().st_size

        contents_proc = run_command_capture(["dpkg-deb", "-c", str(resolved)], timeout=20)
        install_loc, binaries = infer_deb_install_location(contents_proc.stdout, pkg_name)
        launch_cmd = [binaries[0]] if binaries else None

        return PackageMetadata(
            file_path=resolved,
            package_type=PackageType.DEB,
            name=pkg_name,
            version=version,
            size_bytes=size_bytes,
            developer=developer,
            install_location=install_loc,
            description=description,
            package_id=pkg_name,
            launch_command=launch_cmd,
            can_install=has_command("apt-get") or has_command("dpkg"),
            extension_badge=".deb",
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        resolved = file_path.resolve()
        meta = self.inspect_file(resolved)

        if not has_command("apt-get") and not has_command("dpkg"):
            return OperationResult(
                target_name=meta.name,
                success=False,
                message="Sistemde 'apt-get' veya 'dpkg' bulunamadı.",
            )

        if on_output:
            on_output(f".deb paketi kuruluyor: {resolved.name}")

        # Modern apt-get yerel .deb dosyalarını bağımlılıklarıyla birlikte kurar
        if has_command("apt-get"):
            rc, logs = run_command_streaming(
                ["apt-get", "install", "-y", str(resolved)],
                privileged=True,
                on_output=on_output,
            )
            if rc == 0:
                return OperationResult(
                    target_name=meta.name,
                    success=True,
                    message=f"{meta.name} başarıyla kuruldu.",
                    logs=logs,
                    launch_command=meta.launch_command,
                )
            # Bağımlılık onarımı gerekirse apt-get -f install dene
            if on_output:
                on_output("Bağımlılıklar kontrol ediliyor (apt-get install -f -y)...")
            rc_fix, logs_fix = run_command_streaming(
                ["apt-get", "install", "-f", "-y"],
                privileged=True,
                on_output=on_output,
            )
            combined_logs = f"{logs}\n{logs_fix}".strip()
            if rc_fix == 0 and self._is_package_installed(meta.package_id):
                return OperationResult(
                    target_name=meta.name,
                    success=True,
                    message=f"{meta.name} bağımlılıklarıyla birlikte kuruldu.",
                    logs=combined_logs,
                    launch_command=meta.launch_command,
                )
            return OperationResult(
                target_name=meta.name,
                success=False,
                message=f"{meta.name} kurulumu başarısız oldu (çıkış kodu: {rc}).",
                logs=combined_logs,
            )

        # Yedek: sadece dpkg varsa
        rc, logs = run_command_streaming(
            ["dpkg", "-i", str(resolved)],
            privileged=True,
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

    def _is_package_installed(self, package_name: str) -> bool:
        if not package_name or not has_command("dpkg-query"):
            return False
        proc = run_command_capture(
            ["dpkg-query", "-W", "-f=${Status}", package_name],
            timeout=10,
        )
        return proc.returncode == 0 and "install ok installed" in proc.stdout

    def list_installed(self) -> list[InstalledApp]:
        if not has_command("dpkg-query"):
            return []

        # 1. Tüm kurulu DEB paketlerinin sürüm ve boyut bilgilerini tek çağrıda al
        proc = run_command_capture(
            [
                "dpkg-query",
                "-W",
                "-f=${Package}\t${Version}\t${Installed-Size}\t${Status}\n",
            ],
            timeout=20,
        )
        if proc.returncode != 0:
            return []

        pkg_info: dict[str, tuple[str, Optional[int]]] = {}
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            pkg, version, size_kb, status = parts[0], parts[1], parts[2], parts[3]
            if "install ok installed" not in status:
                continue
            try:
                size_bytes: Optional[int] = int(size_kb) * 1024 if size_kb else None
            except ValueError:
                size_bytes = None
            pkg_info[pkg] = (version, size_bytes)

        # 2. Masaüstü uygulamalarını .desktop dosyaları üzerinden tespit et (temiz kullanıcı listesi)
        desktop_files = self._collect_system_desktop_files()
        if not desktop_files:
            return []

        # Tüm .desktop dosyalarının hangi DEB paketine ait olduğunu tek dpkg-query -S ile çöz
        file_to_pkg = self._map_files_to_packages(list(desktop_files.keys()))

        apps_by_pkg: dict[str, InstalledApp] = {}
        for desktop_path, (display_name, exec_bins, comment) in desktop_files.items():
            pkg = file_to_pkg.get(desktop_path)
            if not pkg or pkg not in pkg_info:
                continue
            version, size_bytes = pkg_info[pkg]
            if pkg in apps_by_pkg:
                # Mevcut pakete ek ikili adlarını ekle
                for b in exec_bins:
                    if b not in apps_by_pkg[pkg].binary_names:
                        apps_by_pkg[pkg].binary_names.append(b)
                continue
            apps_by_pkg[pkg] = InstalledApp(
                app_id=pkg,
                name=display_name or pkg,
                version=format_version(version),
                package_type=PackageType.DEB,
                size_bytes=size_bytes,
                description=comment,
                binary_names=exec_bins,
                desktop_file=desktop_path,
                extra_identifiers=[pkg],
            )

        return sorted(apps_by_pkg.values(), key=lambda a: a.name.lower())

    def _collect_system_desktop_files(self) -> dict[str, tuple[str, list[str], str]]:
        """/usr/share/applications içindeki görünür .desktop dosyalarını okur."""
        result: dict[str, tuple[str, list[str], str]] = {}
        app_dir = Path("/usr/share/applications")
        if not app_dir.is_dir():
            return result

        for entry in app_dir.glob("*.desktop"):
            if not entry.is_file():
                continue
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(entry, encoding="utf-8")
            except (OSError, configparser.Error, UnicodeDecodeError):
                continue
            if not parser.has_section("Desktop Entry"):
                continue
            section = parser["Desktop Entry"]
            if section.get("NoDisplay", "").lower() == "true":
                continue
            if section.get("Hidden", "").lower() == "true":
                continue
            if section.get("Type", "Application") != "Application":
                continue

            name = (
                section.get("Name[tr]")
                or section.get("Name")
                or entry.stem
            ).strip()
            comment = (
                section.get("Comment[tr]") or section.get("Comment") or ""
            ).strip()
            exec_line = section.get("Exec", "")
            exec_tokens = parse_desktop_exec(exec_line)
            bins: list[str] = []
            if exec_tokens:
                first_bin = Path(exec_tokens[0]).name
                if first_bin and first_bin not in ("env", "sh", "bash", "python3"):
                    bins.append(first_bin)
            result[str(entry)] = (name, bins, comment)
        return result

    def _map_files_to_packages(self, paths: list[str]) -> dict[str, str]:
        mapping: dict[str, str] = {}
        if not paths:
            return mapping
        # Komut satırı limitini aşmamak için 200'lük parçalarla sorgula
        chunk_size = 200
        for i in range(0, len(paths), chunk_size):
            chunk = paths[i : i + chunk_size]
            proc = run_command_capture(["dpkg-query", "-S", *chunk], timeout=20)
            for line in proc.stdout.splitlines():
                if ": " not in line:
                    continue
                pkg_part, _, path_part = line.partition(": ")
                pkg_name = pkg_part.split(",")[0].split(":")[0].strip()
                if pkg_name and path_part.strip():
                    mapping[path_part.strip()] = pkg_name
        return mapping

    def uninstall(
        self,
        app: InstalledApp,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        if not has_command("apt-get"):
            return OperationResult(
                target_name=app.name,
                success=False,
                message="Sistemde 'apt-get' aracı bulunamadı.",
                app=app,
            )
        if on_output:
            on_output(f"APT paketi kaldırılıyor: {app.app_id}")

        rc, logs = run_command_streaming(
            ["apt-get", "remove", "-y", app.app_id],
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
