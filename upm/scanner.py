"""Gelişmiş Tarama motoru — kaldırılan uygulamaların artık dosya ve klasörlerini güvenli biçimde bulur ve temizler."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Iterable, Optional, Sequence

from upm.models import InstalledApp, LeftoverItem
from upm.utils.formatters import calculate_path_size
from upm.utils.privilege import LogCallback, run_command_streaming

# Yanlış pozitif eşleşmeleri önlemek için çok genel sözcükler dışlanır
_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "app",
        "apps",
        "application",
        "applications",
        "bin",
        "usr",
        "lib",
        "opt",
        "etc",
        "var",
        "com",
        "org",
        "net",
        "io",
        "dev",
        "linux",
        "gnu",
        "gtk",
        "qt",
        "desktop",
        "default",
        "common",
        "data",
        "core",
        "base",
        "main",
        "cli",
        "gui",
        "pro",
        "free",
        "open",
        "system",
        "user",
        "home",
        "local",
        "share",
        "config",
        "cache",
        "state",
        "runtime",
        "platform",
        "theme",
        "themes",
        "icon",
        "icons",
        "font",
        "fonts",
        "client",
        "server",
        "tool",
        "tools",
        "manager",
        "viewer",
        "editor",
        "player",
    }
)

# Asla doğrudan silinemeyecek kritik sistem dizinleri
_CRITICAL_SYSTEM_PATHS: frozenset[str] = frozenset(
    {
        "/",
        "/bin",
        "/boot",
        "/dev",
        "/etc",
        "/home",
        "/lib",
        "/lib32",
        "/lib64",
        "/media",
        "/mnt",
        "/opt",
        "/proc",
        "/root",
        "/run",
        "/sbin",
        "/snap",
        "/srv",
        "/sys",
        "/tmp",
        "/usr",
        "/usr/bin",
        "/usr/include",
        "/usr/lib",
        "/usr/lib64",
        "/usr/local",
        "/usr/local/bin",
        "/usr/local/etc",
        "/usr/local/lib",
        "/usr/local/share",
        "/usr/sbin",
        "/usr/share",
        "/usr/share/applications",
        "/var",
        "/var/cache",
        "/var/lib",
        "/var/log",
        "/var/tmp",
    }
)


def get_protected_paths(home_dir: Optional[Path] = None) -> set[Path]:
    """Asla doğrudan silinemeyecek tüm sistem ve kullanıcı temel dizinlerini döndürür."""
    home = (home_dir or Path.home()).resolve()
    protected: set[Path] = {Path(p) for p in _CRITICAL_SYSTEM_PATHS}
    protected.update(
        {
            home,
            home.parent,
            home / ".config",
            home / ".local",
            home / ".local" / "share",
            home / ".local" / "share" / "applications",
            home / ".local" / "state",
            home / ".local" / "bin",
            home / ".cache",
            home / ".var",
            home / ".var" / "app",
            home / "Applications",
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            home / "Music",
            home / "Pictures",
            home / "Videos",
        }
    )
    return protected


def get_allowed_scan_roots(
    home_dir: Optional[Path] = None,
    system_root: Optional[Path] = None,
) -> list[tuple[Path, bool, bool]]:
    """Taranacak konumları döndürür: (dizin_yolu, requires_root, is_applications_dir)."""
    home = (home_dir or Path.home()).resolve()
    sys_base = (system_root or Path("/")).resolve()

    return [
        (home / ".config", False, False),
        (home / ".local" / "share", False, False),
        (home / ".cache", False, False),
        (home / ".local" / "state", False, False),
        (home / ".var" / "app", False, False),
        (home / ".local" / "share" / "applications", False, True),
        (sys_base / "etc", True, False),
        (sys_base / "var" / "lib", True, False),
        (sys_base / "opt", True, False),
        (sys_base / "usr" / "local" / "share", True, False),
    ]


def is_safe_to_delete(
    path: Path,
    *,
    home_dir: Optional[Path] = None,
    system_root: Optional[Path] = None,
) -> bool:
    """Bir yolun güvenle silinebilir bir uygulama artığı olup olmadığını sıkı kurallarla doğrular.

    Kurallar:
    1. Kritik sistem veya temel kullanıcı dizinleri asla silinemez.
    2. Yol, izin verilen tarama köklerinden birinin *doğrudan veya iç* alt öğesi olmalıdır.
    3. Kök dizinin kendisi (depth <= 1 veya tarama köküne eşit) asla silinemez.
    """
    try:
        # Symlink'i takip etmeden normalize et (böylece kötü niyetli symlink hedefi dışarı çıkamaz)
        normalized = Path(os.path.abspath(str(path)))
    except OSError:
        return False

    if len(normalized.parts) <= 2:
        return False

    protected = get_protected_paths(home_dir=home_dir)
    if normalized in protected:
        return False

    # İzin verilen tarama köklerinden en az birinin gerçek alt öğesi olmalı
    allowed_roots = [
        Path(os.path.abspath(str(root)))
        for root, _, _ in get_allowed_scan_roots(
            home_dir=home_dir, system_root=system_root
        )
    ]
    for root in allowed_roots:
        if normalized == root:
            return False
        try:
            normalized.relative_to(root)
            return True
        except ValueError:
            continue

    return False


def build_app_tokens(app: InstalledApp) -> set[str]:
    """Bir uygulamanın paket adı, ikili adı ve App ID'sinden eşleştirme anahtarları üretir."""
    raw_candidates: list[str] = [
        app.app_id,
        app.name,
        *app.binary_names,
        *app.extra_identifiers,
    ]
    if app.install_path:
        raw_candidates.append(Path(app.install_path).stem)

    tokens: set[str] = set()
    for raw in raw_candidates:
        if not raw:
            continue
        cleaned = raw.strip().lower()
        # Yol biçimindeyse sadece dosya adını al
        if "/" in cleaned:
            cleaned = Path(cleaned).stem.lower()
        # Uzantı temizliği
        cleaned = re.sub(r"\.(appimage|desktop|deb|rpm)$", "", cleaned)
        if not cleaned:
            continue

        # Tam belirteci ekle (ör. org.mozilla.firefox)
        if len(cleaned) >= 3 and cleaned not in _GENERIC_TOKENS:
            tokens.add(cleaned)

        # Ters DNS App ID'nin son parçası (ör. org.mozilla.firefox -> firefox)
        if "." in cleaned:
            last_part = cleaned.split(".")[-1]
            if len(last_part) >= 3 and last_part not in _GENERIC_TOKENS:
                tokens.add(last_part)

        # Boşluk / tire / alt çizgi normalizasyonları
        slug = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
        compact = re.sub(r"[^a-z0-9]+", "", cleaned)
        for variant in (slug, compact):
            if len(variant) >= 4 and variant not in _GENERIC_TOKENS:
                tokens.add(variant)

    return tokens


def _entry_matches_tokens(entry_name: str, tokens: set[str]) -> bool:
    """Bir dosya/klasör adının uygulama belirteçleriyle güvenli eşleşip eşleşmediğini kontrol eder."""
    name_low = entry_name.lower()
    stem_low = re.sub(r"\.(desktop|conf|cfg|ini|json|yaml|yml|db|sqlite|log)$", "", name_low)

    for token in tokens:
        if name_low == token or stem_low == token:
            return True
        # Önek eşleşmesi: token-foo, token_foo, token.foo (ör. firefox-esr, org.mozilla.firefox.desktop)
        for sep in ("-", "_", "."):
            if name_low.startswith(f"{token}{sep}"):
                return True
        # UPM AppImage .desktop kısayolları: upm-appimage-<token>.desktop
        if name_low == f"upm-appimage-{token}.desktop":
            return True

    return False


def _desktop_file_matches_app(desktop_path: Path, app: InstalledApp, tokens: set[str]) -> bool:
    """Yetim .desktop dosyasının adı veya içeriği kaldırılan uygulamayla eşleşiyor mu?"""
    if _entry_matches_tokens(desktop_path.name, tokens):
        return True
    try:
        content = desktop_path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False

    if app.install_path and app.install_path.lower() in content:
        return True
    if app.app_id and len(app.app_id) >= 4 and app.app_id.lower() in content:
        return True
    return False


class LeftoverScanner:
    """Kaldırılan uygulamalar için sistem genelinde artık dosya ve klasör tarayıcısı."""

    def __init__(
        self,
        home_dir: Optional[Path] = None,
        system_root: Optional[Path] = None,
    ) -> None:
        self.home_dir = (home_dir or Path.home()).resolve()
        self.system_root = (system_root or Path("/")).resolve()

    def scan(self, removed_apps: Sequence[InstalledApp]) -> list[LeftoverItem]:
        """Verilen kaldırılmış uygulamalar için tüm tarama konumlarında artıkları bulur."""
        if not removed_apps:
            return []

        app_tokens: list[tuple[InstalledApp, set[str]]] = [
            (app, build_app_tokens(app)) for app in removed_apps
        ]
        scan_roots = get_allowed_scan_roots(
            home_dir=self.home_dir, system_root=self.system_root
        )

        found: list[LeftoverItem] = []
        seen_paths: set[Path] = set()

        for root_dir, requires_root, is_apps_dir in scan_roots:
            if not root_dir.is_dir():
                continue
            try:
                entries = list(root_dir.iterdir())
            except PermissionError:
                continue
            except OSError:
                continue

            for entry in entries:
                norm_entry = Path(os.path.abspath(str(entry)))
                if norm_entry in seen_paths:
                    continue
                if not is_safe_to_delete(
                    norm_entry,
                    home_dir=self.home_dir,
                    system_root=self.system_root,
                ):
                    continue

                matched_app_name: Optional[str] = None
                for app, tokens in app_tokens:
                    if not tokens:
                        continue
                    if is_apps_dir and entry.suffix.lower() == ".desktop":
                        if _desktop_file_matches_app(entry, app, tokens):
                            matched_app_name = app.name
                            break
                    elif _entry_matches_tokens(entry.name, tokens):
                        matched_app_name = app.name
                        break

                if not matched_app_name:
                    continue

                seen_paths.add(norm_entry)
                if is_apps_dir and entry.suffix.lower() == ".desktop":
                    item_type = ".desktop Kısayolu"
                elif entry.is_dir() and not entry.is_symlink():
                    item_type = "Klasör"
                else:
                    item_type = "Dosya"

                size_bytes = calculate_path_size(entry)
                found.append(
                    LeftoverItem(
                        path=norm_entry,
                        item_type=item_type,
                        size_bytes=size_bytes,
                        requires_root=requires_root,
                        matched_app=matched_app_name,
                        selected=True,
                    )
                )

        # Kullanıcı öğeleri önce, ardından büyükten küçüğe sırala
        found.sort(key=lambda item: (item.requires_root, -item.size_bytes, str(item.path)))
        return found

    def delete_items(
        self,
        items: Iterable[LeftoverItem],
        on_output: Optional[LogCallback] = None,
    ) -> tuple[int, list[str], int, str]:
        """Seçili artıkları güvenlik filtresinden geçirerek siler.

        Returns:
            (deleted_count, errors, reclaimed_bytes, logs)
        """
        logs: list[str] = []
        errors: list[str] = []
        deleted_count = 0
        reclaimed_bytes = 0

        def emit(msg: str) -> None:
            logs.append(msg)
            if on_output:
                on_output(msg)

        user_items: list[LeftoverItem] = []
        root_items: list[LeftoverItem] = []

        for item in items:
            if not is_safe_to_delete(
                item.path, home_dir=self.home_dir, system_root=self.system_root
            ):
                msg = f"Güvenlik engeli: Korumalı dizin atlandı -> {item.path}"
                emit(msg)
                errors.append(msg)
                continue
            if item.requires_root:
                root_items.append(item)
            else:
                user_items.append(item)

        # 1. Kullanıcı dizinindeki öğeleri normal izinle sil
        for item in user_items:
            try:
                if item.path.is_symlink() or item.path.is_file():
                    item.path.unlink(missing_ok=True)
                elif item.path.is_dir():
                    shutil.rmtree(item.path)
                else:
                    continue
                deleted_count += 1
                reclaimed_bytes += item.size_bytes
                emit(f"Silindi: {item.path}")
            except OSError as exc:
                err = f"Silinemedi ({item.path}): {exc}"
                emit(err)
                errors.append(err)

        # 2. Sistem geneli öğeleri tek bir pkexec rm -rf -- çağrısıyla güvenli biçimde sil
        if root_items:
            root_paths = [str(item.path) for item in root_items]
            emit(f"Yönetici izni ile {len(root_paths)} sistem öğesi temizleniyor...")
            rc, cmd_logs = run_command_streaming(
                ["rm", "-rf", "--", *root_paths],
                privileged=True,
                on_output=on_output,
            )
            if cmd_logs:
                logs.append(cmd_logs)
            if rc == 0:
                for item in root_items:
                    deleted_count += 1
                    reclaimed_bytes += item.size_bytes
                    emit(f"Sistem öğesi silindi: {item.path}")
            else:
                err = f"Sistem öğeleri silinemedi (çıkış kodu: {rc})."
                emit(err)
                errors.append(err)

        return deleted_count, errors, reclaimed_bytes, "\n".join(logs)
